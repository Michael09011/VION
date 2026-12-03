"""Bounded XMLTV ingestion, matching and persistent schedules."""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import gzip
import io
import re
import unicodedata

from lxml import etree

from .library import read_limited

MAX_DOWNLOAD = 30_000_000
MAX_XML = 120_000_000
ALIASES = (
    ("ntv", "日本テレビ", "日テレ"), ("tbs", "tbsテレビ"),
    ("fuji tv", "フジテレビ"), ("tv asahi", "テレビ朝日"), ("tv tokyo", "テレビ東京"),
    ("mbs", "毎日放送"), ("abc", "朝日放送"), ("ytv", "読売テレビ"),
    ("space shower tv", "スペースシャワーtv"), ("kayo pops", "歌謡ポップスチャンネル"),
)


def normalize(name):
    name = unicodedata.normalize("NFKC", name).casefold().strip()
    name = re.sub(r"(?:\s+|\s*\()(?:hd|sd|4k|uhd)\)?$", "", name)
    return "".join(name.split())


CANONICAL = {normalize(alias): normalize(group[0]) for group in ALIASES for alias in group}


def timestamp(value):
    if not value:
        raise ValueError("Missing XMLTV timestamp")
    match = re.fullmatch(r"(\d{14})(?:\s+(Z|[+-]\d{4}))?", value.strip())
    if not match:
        raise ValueError("Invalid XMLTV timestamp")
    return int(datetime.strptime(match[1] + (match[2] or "+0000"), "%Y%m%d%H%M%S%z").timestamp())


@dataclass(frozen=True)
class Programme:
    station: str
    start: int
    stop: int
    title: str
    description: str


def parse_xmltv(raw):
    if len(raw) > MAX_DOWNLOAD:
        raise ValueError("The XMLTV download exceeds the size limit")
    if raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            raw = stream.read(MAX_XML + 1)
    if len(raw) > MAX_XML:
        raise ValueError("The decompressed XMLTV exceeds the size limit")
    if re.search(rb"<!DOCTYPE", raw.replace(b"\x00", b""), re.I):
        raise ValueError("XMLTV documents with DTDs are disabled")
    root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    if root.getroottree().docinfo.doctype or root.tag != "tv":
        raise ValueError("Expected XMLTV data without a DTD")
    stations = {}
    for row in root.iterfind("channel"):
        if identifier := row.get("id"):
            stations[identifier] = tuple(
                label.text.strip() for label in row.iterfind("display-name") if label.text and label.text.strip()
            )
    if not stations:
        raise ValueError("No XMLTV channels found")
    programmes = []
    for row in root.iterfind("programme"):
        station, title = row.get("channel"), row.findtext("title")
        if station not in stations or not title:
            continue
        try:
            start, stop = timestamp(row.get("start")), timestamp(row.get("stop"))
        except ValueError:
            continue
        if start < stop:
            programmes.append(Programme(station, start, stop, title, row.findtext("desc") or ""))
    return stations, programmes


def match(channel, stations):
    for identifier, reason in ((channel.epg_id, "EPG ID"), (channel.tvg_id, "TVG ID")):
        if identifier and identifier in stations:
            return identifier, reason
    name = normalize(channel.name)
    exact = [identifier for identifier, labels in stations.items() if name in map(normalize, labels)]
    if exact:
        return (exact[0], "Exact channel name") if len(exact) == 1 else (None, "Ambiguous name")
    alias = CANONICAL.get(name)
    if alias:
        candidates = [
            identifier for identifier, labels in stations.items()
            if any(CANONICAL.get(normalize(label)) == alias for label in labels)
        ]
        if candidates:
            return (candidates[0], "Channel alias") if len(candidates) == 1 else (None, "Ambiguous alias")
    return None, "No matching channel"


class Guide:
    def __init__(self, library):
        self.connect = library.connect
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS epg_source (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, location TEXT NOT NULL,
                    remote INTEGER NOT NULL, priority INTEGER NOT NULL, updated INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS epg_label (
                    source INTEGER NOT NULL REFERENCES epg_source(id) ON DELETE CASCADE,
                    station TEXT NOT NULL, label TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS epg_label_source ON epg_label(source, station);
                CREATE TABLE IF NOT EXISTS epg_programme (
                    source INTEGER NOT NULL REFERENCES epg_source(id) ON DELETE CASCADE,
                    station TEXT NOT NULL, start INTEGER NOT NULL, stop INTEGER NOT NULL,
                    title TEXT NOT NULL, description TEXT NOT NULL,
                    PRIMARY KEY(source, station, start, title)
                );
                CREATE INDEX IF NOT EXISTS epg_programme_window ON epg_programme(stop, start);
                CREATE TABLE IF NOT EXISTS epg_mapping (
                    channel INTEGER PRIMARY KEY REFERENCES channels(id) ON DELETE CASCADE,
                    source INTEGER NOT NULL REFERENCES epg_source(id) ON DELETE CASCADE,
                    station TEXT NOT NULL
                );
            """)

    def sources(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT id, name, location, remote, priority, updated FROM epg_source ORDER BY priority, id").fetchall()

    def source_stats(self):
        with closing(self.connect()) as db:
            return {
                source: (stations, programmes) for source, stations, programmes in db.execute("""
                    SELECT id,
                        (SELECT COUNT(DISTINCT station) FROM epg_label WHERE source=id),
                        (SELECT COUNT(*) FROM epg_programme WHERE source=id)
                    FROM epg_source
                """)
            }

    def save(self, name, location, remote, priority, identifier=None):
        raw, _ = read_limited(location, MAX_DOWNLOAD, remote=remote)
        stations, programmes = parse_xmltv(raw)
        stamp = int(datetime.now(timezone.utc).timestamp())
        with closing(self.connect()) as db, db:
            if identifier is None:
                identifier = db.execute(
                    "INSERT INTO epg_source(name, location, remote, priority, updated) VALUES (?, ?, ?, ?, ?)",
                    (name, location, remote, priority, stamp),
                ).lastrowid
            else:
                if not db.execute(
                    "UPDATE epg_source SET name=?, location=?, remote=?, priority=?, updated=? WHERE id=?",
                    (name, location, remote, priority, stamp, identifier),
                ).rowcount:
                    raise ValueError("The EPG source was removed")
                db.execute("DELETE FROM epg_label WHERE source=?", (identifier,))
                db.execute("DELETE FROM epg_programme WHERE source=?", (identifier,))
            db.executemany("INSERT INTO epg_label VALUES (?, ?, ?)", (
                (identifier, station, label) for station, labels in stations.items() for label in labels or ("",)
            ))
            db.executemany("INSERT OR IGNORE INTO epg_programme VALUES (?, ?, ?, ?, ?, ?)", (
                (identifier, row.station, row.start, row.stop, row.title, row.description) for row in programmes
            ))
        return identifier

    def remove(self, identifier):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM epg_source WHERE id=?", (identifier,))

    def stations(self, source):
        stations = {}
        with closing(self.connect()) as db:
            for station, label in db.execute("SELECT station, label FROM epg_label WHERE source=?", (source,)):
                stations.setdefault(station, []).append(label)
        return stations

    def set_mapping(self, channel, source=None, station=None):
        with closing(self.connect()) as db, db:
            if source is None:
                db.execute("DELETE FROM epg_mapping WHERE channel=?", (channel,))
            else:
                if not db.execute("SELECT 1 FROM epg_label WHERE source=? AND station=?", (source, station)).fetchone():
                    raise ValueError("The XMLTV channel no longer exists")
                db.execute("INSERT OR REPLACE INTO epg_mapping VALUES (?, ?, ?)", (channel, source, station))

    def resolve(self, entry):
        with closing(self.connect()) as db:
            mapping = db.execute("SELECT source, station FROM epg_mapping WHERE channel=?", (entry.id,)).fetchone()
        manual = {entry.id: mapping} if mapping else {}
        sources = [source for source, *_ in self.sources()]
        return resolve_channel(entry, manual, {source: self.stations(source) for source in sources})

    def schedule(self, source, station, start, stop):
        with closing(self.connect()) as db:
            return [Programme(*row) for row in db.execute("""
                SELECT station, start, stop, title, description FROM epg_programme
                WHERE source=? AND station=? AND stop>? AND start<? ORDER BY start
            """, (source, station, start, stop))]

    def timeline(self, entries, start, stop):
        """Load programme rows and mapping diagnostics from one database snapshot."""
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            sources = db.execute(
                "SELECT id, name FROM epg_source ORDER BY priority, id"
            ).fetchall()
            manual = {
                channel: (source, station) for channel, source, station in
                db.execute("SELECT channel, source, station FROM epg_mapping")
            }
            labels_by_source = {identifier: {} for identifier, _ in sources}
            names = dict(sources)
            for source, station, label in db.execute("SELECT source, station, label FROM epg_label"):
                labels_by_source[source].setdefault(station, []).append(label)
            schedule = {}
            for programme in db.execute("""
                SELECT source, station, start, stop, title, description FROM epg_programme
                WHERE stop>? AND start<? ORDER BY start
            """, (start, stop)):
                source, *record = programme
                row = Programme(*record)
                schedule.setdefault((source, row.station), []).append(row)
        rows = []
        for entry in entries:
            source, station, reason = resolve_channel(entry, manual, labels_by_source)
            rows.append((entry, schedule.get((source, station), ()), reason, names.get(source, ""), station))
        return rows


def resolve_channel(entry, manual, labels_by_source):
    if entry.id in manual:
        source, station = manual[entry.id]
        if station in labels_by_source.get(source, {}):
            return source, station, "Manual mapping"
        return None, None, "Manual station missing"

    candidates = [(source, *match(entry.channel, labels)) for source, labels in labels_by_source.items()]
    for preferred in ("EPG ID", "TVG ID", "Exact channel name", "Channel alias"):
        for source, station, reason in candidates:
            if reason == preferred:
                return source, station, reason
    reason = next((reason for _, _, reason in candidates if reason.startswith("Ambiguous")), "No matching channel")
    return None, None, reason
