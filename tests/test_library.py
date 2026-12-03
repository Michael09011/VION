import json
import tempfile
import unittest
from pathlib import Path

from vion.library import Channel, Library, parse_playlist


class PlaylistTests(unittest.TestCase):
    def test_vidlync(self):
        content = {"categories": [{"id": 4, "name": "News"}], "channels": [
            {"id": 9, "name": "News", "stream_url": "https://example.test/news",
             "category_id": 4, "epg_id": "news.jp", "country": "JP"},
            {"name": "Unsafe", "stream_url": "file:///private"},
        ]}
        row, = parse_playlist(json.dumps(content).encode())
        self.assertEqual((row.key, row.category, row.epg_id, row.country), ("9", "News", "news.jp", "JP"))

    def test_m3u_metadata_and_relative_paths(self):
        row, = parse_playlist(
            b'#EXTM3U\n#EXTINF:-1 tvg-id="abc" group-title="News, Local",ABC\nstreams/a\n',
            "https://example.test/lists/main.m3u",
        )
        self.assertEqual((row.name, row.tvg_id, row.category), ("ABC", "abc", "News, Local"))
        self.assertEqual(row.url, "https://example.test/lists/streams/a")

    def test_hls_is_one_channel(self):
        url = "https://example.test/live.m3u8"
        row, = parse_playlist(b"#EXTM3U\n#EXT-X-TARGETDURATION:4\nsegment.ts\n", url)
        self.assertEqual(row.url, url)

    def test_bad_payloads(self):
        for payload in (b'{"channels":null}', b"#EXTM3U\nfile:///tmp/x", b"x" * 2_000_001):
            with self.subTest(size=len(payload)), self.assertRaises(ValueError):
                parse_playlist(payload)


class StorageTests(unittest.TestCase):
    def test_refresh_restores_channel_preferences_and_delete_cascades(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "library.sqlite3"
            db = Library(path)
            channel = Channel("a", "First", "https://example.test/live")
            source = db.save("Feed", "remote", "https://example.test/m3u", [channel])
            entry, = db.entries()
            db.toggle_favorite(entry.id)
            db.watched(entry.id)
            db.save("Feed", "remote", "https://example.test/m3u", [], source)
            self.assertEqual(db.entries(), [])
            db.save("Updated", "remote", "https://example.test/m3u", [channel], source)
            entry, = Library(path).entries()
            self.assertTrue(entry.favorite)
            self.assertIsNotNone(entry.watched)
            db.remove(source)
            self.assertEqual(db.entries(), [])
