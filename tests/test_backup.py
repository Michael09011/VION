from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from vion.backup import automatic_backup, backup_folder, export_backup, read_backup, remove_playlist, restore, snapshot
from vion.epg import Guide
from vion.library import Channel, Library, fetch_playlist
from vion.userdata import open_profile


class BackupTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.library = Library(self.root / "source" / "library.sqlite3")
        self.guide = Guide(self.library)
        m3u = self.root / "local.m3u"
        m3u.write_text("#EXTM3U\n#EXTINF:-1 tvg-id=\"korea\",Korea\nhttps://example.org/korea.m3u8")
        feed = self.root / "remote.json"
        feed.write_text(json.dumps([dict(name="Japan", url="https://user:pw@example.org/japan.ts?token=hidden",
                                         tvg_id="japan", headers={"User-Agent": "hidden/header"})]))
        remote = fetch_playlist("local", str(feed))
        local = fetch_playlist("local", str(m3u))
        self.json_source = self.library.save("JSON", "remote", "https://example.org/channels.json",
                                             remote.channels, format_=remote.format)
        self.m3u_source = self.library.save("M3U", "local", str(m3u), local.channels, format_=local.format)
        self.library.move(self.m3u_source, -1)
        self.library.toggle_playlist_favorite(self.m3u_source)
        self.guide_file = self.root / "guide.xml"
        self.guide_file.write_text('<tv><channel id="korea"><display-name>Korea</display-name></channel></tv>')
        guide_id = self.guide.save("Test EPG", str(self.guide_file), False, 1)
        self.channel = next(entry.id for entry in self.library.entries() if entry.source_id == self.m3u_source)
        self.library.watched(self.channel)
        self.library.toggle_favorite(self.channel)
        self.library.set_playback(self.channel, "aspect", "4:3")
        self.guide.set_mapping(self.channel, guide_id, "korea")
        with closing(self.library.connect()) as db, db:
            db.executemany("INSERT INTO preferences VALUES (?,?)", [
                ("decoder", '"no"'), ("language", '"ja"'), ("last_channel", str(self.channel)),
                ("selected_playlist", str(self.m3u_source)), ("auth/token", '"hidden"'),
            ])

    def export(self, **options):
        path = self.root / "backup.vionbackup"
        export_backup(self.library, path, **options)
        return path

    def new_library(self):
        library = Library(self.root / "target" / "library.sqlite3")
        Guide(library)
        return library

    def test_portable_restore_and_sensitive_redaction(self):
        backup = self.export()
        for secret in ("user:pw", "hidden", "auth/token"):
            self.assertNotIn(secret, backup.read_text())
        target = self.new_library()
        self.assertEqual(read_backup(backup)[0], "profile")
        restore(target, read_backup(backup)[1], replace_all=True)
        sources = target.playlists()
        self.assertEqual([(s.name, s.format, bool(s.favorite)) for s in sources],
                         [("M3U", "m3u", True), ("JSON", "json", False)])
        self.assertEqual(sources[1].location, "https://example.org/channels.json")
        entry = next(row for row in target.entries() if row.id == self.channel)
        self.assertEqual(entry.channel.url, "https://example.org/korea.m3u8")
        self.assertEqual(target.favorites(), [self.channel])
        self.assertIsNotNone(entry.watched)
        self.assertEqual(target.playback(entry.id), {"aspect": "4:3"})
        self.assertEqual(Guide(target).resolve(entry)[1:], ("korea", "Manual mapping"))
        with closing(target.connect()) as db:
            self.assertEqual(json.loads(db.execute("SELECT value FROM preferences WHERE key='decoder'").fetchone()[0]), "no")

    def test_refresh_after_reauthorizing_preserves_redacted_channel_id(self):
        japan = next(entry for entry in self.library.entries() if entry.source_id == self.json_source)
        self.library.toggle_favorite(japan.id)
        target = self.new_library()
        restore(target, read_backup(self.export())[1], replace_all=True)
        fresh = "https://example.org/japan.ts?token=reissued"
        target.save("JSON", "remote", "https://example.org/channels.json",
                    [Channel(fresh, japan.channel.name, fresh, tvg_id=japan.channel.tvg_id)],
                    source_id=self.json_source)
        entry = next(entry for entry in target.entries() if entry.source_id == self.json_source)
        self.assertEqual(entry.id, japan.id)
        self.assertTrue(entry.favorite)
        self.assertEqual(entry.channel.url, fresh)

    def test_merge_keeps_existing_ids_and_remaps_relations(self):
        target = self.new_library()
        target.save("Other", "remote", "https://example.org/other", [Channel("other", "Other", "https://example.org/other.ts")])
        source_id = target.save("Existing local", "local", str(self.root / "local.m3u"), [
            Channel("rotated", "Korea", "https://example.org/rotated.m3u8", tvg_id="korea"),
        ])
        existing = next(entry for entry in target.entries() if entry.source_id == source_id)
        self.assertNotEqual(existing.id, 1)
        payload = read_backup(self.export())[1]
        for _ in range(2):
            restore(target, payload)
        self.assertEqual(len(target.playlists()), 3)
        self.assertEqual(len(target.entries()), 3)
        self.assertEqual(target.favorites(), [existing.id])
        current = next(row for row in target.entries() if row.id == existing.id)
        self.assertEqual(current.channel.url, existing.channel.url)
        self.assertEqual(Guide(target).resolve(current)[1:], ("korea", "Manual mapping"))
        with closing(target.connect()) as db:
            self.assertEqual(json.loads(db.execute("SELECT value FROM preferences WHERE key='last_channel'").fetchone()[0]), existing.id)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_checksum_failure_and_transaction_rollback(self):
        file = self.export()
        file.write_bytes(file.read_bytes().replace(b"Korea", b"Other"))
        with self.assertRaisesRegex(ValueError, "checksum"):
            read_backup(file)
        payload = read_backup(self.export())[1]
        payload["tables"]["epg_mapping"][0]["channel"] = 99999
        with self.assertRaises(KeyError):
            restore(self.library, payload, replace_all=True)
        self.assertEqual(self.library.favorites(), [self.channel])
        self.assertEqual(len(self.library.playlists()), 2)
        backups = list(backup_folder(self.library.path).glob("*.vionbackup"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(read_backup(backups[0])[0], "profile")

    def test_playlist_export_and_backup_rotation(self):
        target = self.new_library()
        kind, data = read_backup(self.export(source_id=self.m3u_source))
        self.assertEqual(kind, "playlist")
        restore(target, data)
        self.assertEqual(len(target.playlists()), 1)
        for _ in range(6):
            with closing(self.library.connect()) as db:
                automatic_backup(self.library.path, snapshot(db), "test")
        remove_playlist(self.library, self.m3u_source, backup=True)
        existing = sorted(backup_folder(self.library.path).glob("*.vionbackup"))
        self.assertEqual(len(existing), 5)
        self.assertIn("before-delete", existing[-1].name)
        self.assertEqual(len(read_backup(existing[-1])[1]["tables"]["sources"]), 2)

    def test_older_profile_relocated_once_and_settings_preserved(self):
        support = self.root / "support"
        legacy = support / "VION" / "library.sqlite3"
        legacy.parent.mkdir(parents=True)
        with closing(sqlite3.connect(legacy)) as db, db:
            db.executescript("""
                CREATE TABLE sources(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, location TEXT NOT NULL);
                INSERT INTO sources VALUES(19,'Old IPTV','remote','https://example.org/test.m3u');
            """)
        stable = support / "VION" / "VION" / "library.sqlite3"
        library = open_profile(stable, {"decoder": "no", "volume": 47})
        self.assertEqual(library.playlists()[0].id, 19)
        with closing(library.connect()) as db:
            self.assertEqual(json.loads(db.execute("SELECT value FROM preferences WHERE key='volume'").fetchone()[0]), 47)
        open_profile(stable, {"volume": 80})
        with closing(library.connect()) as db:
            self.assertEqual(json.loads(db.execute("SELECT value FROM preferences WHERE key='volume'").fetchone()[0]), 47)
        self.assertEqual(len(list(backup_folder(stable).glob("*.vionbackup"))), 1)
        with closing(sqlite3.connect(legacy)) as db:
            self.assertEqual(db.execute("SELECT id,name FROM sources").fetchone(), (19, "Old IPTV"))
