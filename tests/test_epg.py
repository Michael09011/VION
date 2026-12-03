import gzip
from pathlib import Path
import tempfile
import unittest

from vion.epg import Guide, match, parse_xmltv, timestamp
from vion.library import Channel, Library

XML = b"""<tv><channel id="ntv"><display-name>NTV</display-name></channel>
<programme channel="ntv" start="20261204180000 +0900" stop="20261204190000 +0900">
<title>Evening news</title><desc>Details</desc></programme></tv>"""


class GuideTests(unittest.TestCase):
    def test_xmltv_gzip_and_timezone(self):
        stations, (programme,) = parse_xmltv(gzip.compress(XML))
        self.assertEqual(stations["ntv"], ("NTV",))
        self.assertEqual(programme.start, timestamp("20261204090000 +0000"))

    def test_dtd_rejected(self):
        with self.assertRaises(ValueError):
            parse_xmltv(b'<!DOCTYPE tv SYSTEM "file:///etc/passwd">' + XML)

    def test_matching_without_cross_station_collisions(self):
        stations = {"a": ["日本テレビ"], "c": ["TBS"], "d": ["BS TBS"], "e": ["TBS News"]}
        def channel(name):
            return Channel(name, name, "")
        self.assertEqual(match(channel("NTV HD"), stations), ("a", "Channel alias"))
        self.assertEqual(match(channel("TBS News HD"), stations), ("e", "Exact channel name"))
        self.assertEqual(match(channel("ABC"), stations)[0], None)
        self.assertEqual(match(channel("NTV"), stations | {"b": ["日テレ"]})[0], None)

    def test_manual_mapping_and_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            library = Library(path / "cache.sqlite")
            library.save("TV", "direct", "", [Channel("x", "Other", "")])
            entry, = library.entries()
            guide = Guide(library)
            file = path / "guide.xml"
            file.write_bytes(XML)
            source = guide.save("Guide", str(file), False, 1)
            self.assertEqual(guide.resolve(entry)[0], None)
            guide.set_mapping(entry.id, source, "ntv")
            self.assertEqual(guide.resolve(entry), (source, "ntv", "Manual mapping"))
            start = timestamp("20261204090000 +0000")
            self.assertEqual(guide.schedule(source, "ntv", start, start + 1)[0].title, "Evening news")
            mapped, = guide.timeline([entry], start, start + 1)
            row, (programme,), reason, source_name, station = mapped
            self.assertEqual((row.id, programme.title, reason, source_name, station),
                             (entry.id, "Evening news", "Manual mapping", "Guide", "ntv"))
            self.assertEqual(guide.source_stats(), {source: (1, 1)})
