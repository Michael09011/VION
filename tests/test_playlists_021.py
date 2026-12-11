import gzip
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from vion.epg import Guide
from vion.library import Channel, Library
from vion.playlist import decode_playlist, headers


class FormatTests(unittest.TestCase):
    def test_nested_bom_redirect_base_and_optional_metadata(self):
        original = json.dumps({"data": {"channels": [
            {"id": 0, "title": "日本テレビ", "stream_url": "streams/日本.m3u8?token=a%2Fb&x=a+b",
             "logo": "icons/1.png", "category_id": 0, "country": None, "live": False},
            {"title": "한국", "url": "../kr.ts", "description": None},
            {"name": "Metadata", "channels": ["Example"], "epg": "example.epg"},
            {"name": "Skip", "stream_url": "file:///etc/hosts"},
        ], "categories": [{"id": 0, "name": "News"}]}}, ensure_ascii=False)
        record = decode_playlist(gzip.compress(original.encode("utf-8-sig")), "https://example.test/list/entry.json")
        self.assertEqual((record.format, record.total, record.skipped), ("json", 4, 1))
        first, second, metadata = record.channels
        self.assertEqual(first.key, "0")
        self.assertEqual(first.category, "News")
        self.assertFalse(first.live)
        self.assertTrue(first.url.endswith("?token=a%2Fb&x=a+b"))
        self.assertIn("%E6", first.url)
        self.assertEqual(second.url, "https://example.test/kr.ts")
        self.assertEqual(metadata.aliases, ["Example"])
        self.assertEqual(metadata.url, "")

    def test_m3u_headers_are_per_entry_and_duplicates_are_preserved(self):
        record = decode_playlist(b"""#EXTM3U
#EXTINF:-1 group-title=News tvg-name="Channel",First
#EXTVLCOPT:http-referrer=https://example.test/
#EXTVLCOPT:http-user-agent=Channel Agent
#EXTVLCOPT:http-origin=https://example.test
https://example.test/live
#EXTINF:-1,Second
https://example.test/live
""")
        first, second = record.channels
        self.assertNotEqual(first.key, second.key)
        self.assertEqual(first.headers, {
            "Referer": "https://example.test/", "User-Agent": "Channel Agent", "Origin": "https://example.test",
        })
        self.assertFalse(second.headers)
        with self.assertRaises(ValueError):
            headers({"User-Agent": "ok\nX-New: nope"}, strict=True)

    def test_kodi_and_url_header_options_are_allowlisted_and_channel_local(self):
        first, second = decode_playlist(b"""#EXTM3U
#EXTINF:-1,First
#KODIPROP:inputstream.adaptive.stream_headers=User-Agent=Kodi&Authorization=private
#KODIPROP:inputstream.adaptive.license_key=https://example.test/license
https://example.test/live|User-Agent=Override+Agent&Referer=https%3A%2F%2Fexample.test%2F
#EXTINF:-1,Second
https://example.test/next
""").channels
        self.assertEqual(first.url, "https://example.test/live")
        self.assertEqual(first.headers, {"User-Agent": "Override Agent", "Referer": "https://example.test/"})
        self.assertEqual(second.headers, {})

    def test_invalid_expected_type_is_actionable(self):
        with self.assertRaisesRegex(ValueError, "Expected JSON"):
            decode_playlist(b"#EXTM3U\nhttps://example.test/live", expected="json")


class PlaylistMigrationTests(unittest.TestCase):
    def test_keeps_legacy_favorite_and_source_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.db"
            with sqlite3.connect(path) as db:
                db.executescript("""
                    CREATE TABLE sources (id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                        kind TEXT NOT NULL, location TEXT NOT NULL);
                    CREATE TABLE channels (id INTEGER PRIMARY KEY,
                        source INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                        provider_key TEXT NOT NULL, content TEXT NOT NULL,
                        active INTEGER NOT NULL DEFAULT 1, favorite INTEGER NOT NULL DEFAULT 0,
                        watched REAL, UNIQUE(source, provider_key));
                    INSERT INTO sources VALUES (42,'Legacy','remote','https://example.test/tv.json');
                """)
                db.execute("INSERT INTO channels VALUES (99,42,'news',?,1,1,12)", (
                    json.dumps(dict(key="news", name="News", url="https://example.test/live")),
                ))
            class LegacyLibrary:
                def connect(self):
                    connection = sqlite3.connect(path)
                    connection.execute("PRAGMA foreign_keys=ON")
                    return connection

            old_guide = Guide(LegacyLibrary())
            xmltv = path.with_suffix(".xml")
            xmltv.write_text('<tv><channel id="news"><display-name>News</display-name></channel></tv>')
            guide_source = old_guide.save("Guide", str(xmltv), False, 1)
            old_guide.set_mapping(99, guide_source, "news")

            library = Library(path)
            with sqlite3.connect(path.with_suffix(".db.pre-source-migration")) as backup:
                columns = {row[1] for row in backup.execute("PRAGMA table_info(sources)")}
                self.assertNotIn("position", columns)
                self.assertEqual(backup.execute("SELECT favorite FROM channels WHERE id=99").fetchone(), (1,))
            entry, = library.entries()
            self.assertEqual((entry.id, entry.source_id, entry.favorite, entry.watched), (99, 42, True, 12))
            self.assertEqual(Guide(library).resolve(entry), (guide_source, "news", "Manual mapping"))
            other = library.save("Second", "remote", "https://example.test/other", [entry.channel])
            self.assertEqual(len(library.entries()), 2)
            library.move(other, -1)
            self.assertEqual([source.id for source in library.playlists()], [other, 42])
            library.source_error(42, "HTTP 503")
            self.assertEqual(library.playlists()[1].error, "HTTP 503")
            library.save("Legacy", "remote", "https://example.test/tv.json",
                         [Channel("news", "News", "https://example.test/live")], 42, format_="json")
            self.assertEqual(library.playlists()[1].error, "")
            self.assertTrue(next(entry for entry in library.entries() if entry.id == 99).favorite)
