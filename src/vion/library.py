"""Playlist ingestion and persistent channel library."""
from contextlib import closing
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urljoin, urlsplit

MAX_PLAYLIST = 2_000_000
ATTR = re.compile(r'([\w-]+)="([^"]*)"')


def is_web_url(value):
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme in {"http", "https"} and bool(url.hostname) and 0 < (url.port or 80) <= 65535
    except ValueError:
        return False


@dataclass(frozen=True)
class Channel:
    key: str
    name: str
    url: str
    logo: str = ""
    category: str = ""
    country: str = ""
    description: str = ""
    stream_type: str = ""
    epg_id: str = ""
    tvg_id: str = ""
    live: bool = True
    featured: bool = False


def read_limited(location, maximum, *, remote=False):
    if remote:
        import httpx

        if not is_web_url(location):
            raise ValueError("Enter a valid HTTP or HTTPS URL")
        content = bytearray()
        with httpx.Client(timeout=12, follow_redirects=True, max_redirects=4) as client:
            with client.stream("GET", location, headers={"Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes(chunk_size=65536):
                    content.extend(chunk)
                    if len(content) > maximum:
                        raise ValueError("Source exceeds the size limit")
        return bytes(content), str(response.url)
    with Path(location).open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("Source exceeds the size limit")
    return data, ""


def parse_playlist(raw, base=""):
    if len(raw) > MAX_PLAYLIST:
        raise ValueError("Playlist exceeds 2 MB")
    document = raw.decode("utf-8-sig").lstrip()
    if document.startswith("#EXTM3U"):
        items = parse_m3u(document, base)
    else:
        items = parse_json(document)
    # Preserve distinct provider IDs even when two entries share a stream.
    channels = {item.key: item for item in items}
    if not channels:
        raise ValueError("The playlist contains no supported channels")
    return list(channels.values())


def parse_json(document):
    payload = json.loads(document)
    if isinstance(payload, list):
        rows, categories = payload, []
    elif isinstance(payload, dict):
        rows, categories = payload.get("channels"), payload.get("categories", [])
    else:
        raise ValueError("Expected a channel list or an object with channels")
    if not isinstance(rows, list) or not isinstance(categories, list):
        raise ValueError("Invalid channels or categories")
    labels = {
        str(row["id"]): str(row.get("name", row["id"]))
        for row in categories if isinstance(row, dict) and "id" in row
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        name, url = row.get("name"), row.get("stream_url")
        if not isinstance(name, str) or not name.strip() or not is_web_url(url):
            continue
        category = str(row.get("category_id") or "")
        yield Channel(
            str(row.get("id") or url), name.strip(), url,
            str(row.get("logo") or ""), labels.get(category, category),
            str(row.get("country") or ""), str(row.get("description") or ""),
            str(row.get("stream_type") or ""), str(row.get("epg_id") or ""),
            str(row.get("tvg_id") or ""), row.get("live", True) is not False,
            row.get("featured") is True,
        )


def parse_m3u(document, base):
    lines = document.splitlines()
    if any(line.upper().startswith(("#EXT-X-TARGETDURATION:", "#EXT-X-STREAM-INF:")) for line in lines):
        if not base:
            raise ValueError("Register an HLS playlist as a direct stream URL")
        yield Channel(base, Path(urlsplit(base).path).stem or "HLS", base, stream_type="hls")
        return
    attributes, name = {}, ""
    for raw in lines[1:]:
        line = raw.strip()
        if line.startswith("#EXTINF:"):
            header, _, title = split_metadata(line)
            attributes = dict(ATTR.findall(header))
            name = title.strip() or attributes.get("tvg-name", "")
        elif line and not line.startswith("#"):
            url = urljoin(base, line) if base else line
            if is_web_url(url):
                tvg_id = attributes.get("tvg-id", "")
                logo = attributes.get("tvg-logo", "")
                yield Channel(
                    url, name or urlsplit(url).hostname, url,
                    urljoin(base, logo) if base and logo else logo,
                    attributes.get("group-title", ""), attributes.get("tvg-country", ""),
                    tvg_id=tvg_id,
                )
            attributes, name = {}, ""


def split_metadata(line):
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        if char == "," and not quoted:
            return line[:index], ",", line[index + 1:]
    return line, "", ""


def load_source(kind, location, name=""):
    if kind == "direct":
        if not is_web_url(location):
            raise ValueError("Enter a valid HTTP or HTTPS URL")
        return [Channel("manual", name, location)]
    raw, base = read_limited(location, MAX_PLAYLIST, remote=kind == "remote")
    return parse_playlist(raw, base)


@dataclass(frozen=True)
class Entry:
    id: int
    source_id: int
    channel: Channel
    favorite: bool
    watched: float | None


class Library:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = path
        with closing(self.connect()) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                    kind TEXT NOT NULL, location TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS channels (
                    id INTEGER PRIMARY KEY, source INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                    provider_key TEXT NOT NULL, content TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
                    favorite INTEGER NOT NULL DEFAULT 0, watched REAL,
                    UNIQUE(source, provider_key)
                );
            """)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def save(self, name, kind, location, channels, source_id=None):
        with closing(self.connect()) as db, db:
            if source_id is None:
                source_id = db.execute(
                    "INSERT INTO sources(name, kind, location) VALUES (?, ?, ?)", (name, kind, location)
                ).lastrowid
            else:
                if not db.execute(
                    "UPDATE sources SET name=?, kind=?, location=? WHERE id=?",
                    (name, kind, location, source_id),
                ).rowcount:
                    raise ValueError("The source was removed")
                db.execute("UPDATE channels SET active=0 WHERE source=?", (source_id,))
            db.executemany("""
                INSERT INTO channels(source, provider_key, content) VALUES (?, ?, ?)
                ON CONFLICT(source, provider_key) DO UPDATE SET content=excluded.content, active=1
            """, ((source_id, channel.key, json.dumps(asdict(channel), ensure_ascii=False))
                  for channel in channels))
            db.execute(
                "DELETE FROM channels WHERE source=? AND active=0 AND favorite=0 AND watched IS NULL",
                (source_id,),
            )
        return source_id

    def sources(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT id, name, kind, location FROM sources ORDER BY name, id").fetchall()

    def remove(self, source_id):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM sources WHERE id=?", (source_id,))

    def entries(self):
        with closing(self.connect()) as db:
            return [
                Entry(id_, source, Channel(**json.loads(content)), bool(favorite), watched)
                for id_, source, content, favorite, watched in
                db.execute("SELECT id, source, content, favorite, watched FROM channels WHERE active=1")
            ]

    def toggle_favorite(self, channel_id):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE channels SET favorite=1-favorite WHERE id=?", (channel_id,))

    def watched(self, channel_id):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE channels SET watched=? WHERE id=?", (time.time(), channel_id))
