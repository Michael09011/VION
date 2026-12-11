"""Playlist ingestion and persistent channel library."""
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sqlite3
import os
import time

from .playlist import MAX_PLAYLIST, Channel, Playlist, address, decode_playlist, is_web_url, parse_playlist


def read_limited(location, maximum, *, remote=False):
    if remote:
        import httpx

        if not is_web_url(location):
            raise ValueError("Enter a valid HTTP or HTTPS URL")
        content = bytearray()
        with httpx.Client(timeout=12, follow_redirects=True, max_redirects=4) as client:
            with client.stream("GET", location, headers={"Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                for chunk in response.iter_raw(chunk_size=65536):
                    content.extend(chunk)
                    if len(content) > maximum:
                        raise ValueError("Source exceeds the size limit")
        return bytes(content), str(response.url)
    with Path(location).open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("Source exceeds the size limit")
    return data, ""


def fetch_playlist(kind, location, name="", expected="auto"):
    if kind == "direct":
        url = address(location)
        if not url:
            raise ValueError("Enter a supported stream URL")
        return Playlist("direct", [Channel("manual", name, url)], 1)
    raw, base = read_limited(location, MAX_PLAYLIST, remote=kind == "remote")
    return decode_playlist(raw, base, expected)


def load_source(kind, location, name=""):
    return fetch_playlist(kind, location, name).channels


@dataclass(frozen=True)
class Source:
    id: int
    name: str
    kind: str
    location: str
    format: str
    expected: str
    headers: dict
    updated: float | None
    error: str
    count: int
    skipped: int
    favorite: bool = False


@dataclass(frozen=True)
class Entry:
    id: int
    source_id: int
    channel: Channel
    favorite: bool
    watched: float | None


class Library:
    def __init__(self, path, *, backup_migration=True):
        path = Path(path)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = path
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with closing(self.connect()) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                    kind TEXT NOT NULL, location TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profile_meta (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS channels (
                    id INTEGER PRIMARY KEY, source INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                    provider_key TEXT NOT NULL, content TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
                    favorite INTEGER NOT NULL DEFAULT 0, watched REAL,
                    UNIQUE(source, provider_key)
                );
            """)
            # Existing source and channel IDs remain valid for favorites, history and EPG.
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(sources)")}
            source_columns = {
                "format": "TEXT NOT NULL DEFAULT ''", "expected": "TEXT NOT NULL DEFAULT 'auto'",
                "headers": "TEXT NOT NULL DEFAULT '{}'", "updated": "REAL",
                "error": "TEXT NOT NULL DEFAULT ''", "position": "INTEGER NOT NULL DEFAULT 0",
                "skipped": "INTEGER NOT NULL DEFAULT 0", "favorite": "INTEGER NOT NULL DEFAULT 0",
            }
            missing = {name: declaration for name, declaration in source_columns.items() if name not in columns}
            channel_columns = {row[1] for row in db.execute("PRAGMA table_info(channels)")}
            existing = db.execute("SELECT 1 FROM sources LIMIT 1").fetchone()
            if backup_migration and existing and (missing or "playback" not in channel_columns):
                from .backup import automatic_backup, snapshot

                automatic_backup(path, snapshot(db), "migration", source_version="legacy")
            for name, declaration in missing.items():
                db.execute(f"ALTER TABLE sources ADD COLUMN {name} {declaration}")
            if "playback" not in channel_columns:
                db.execute("ALTER TABLE channels ADD COLUMN playback TEXT NOT NULL DEFAULT '{}'")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def save(self, name, kind, location, channels, source_id=None, *, format_=None, expected=None, headers=None, skipped=0):
        channels = list(channels)
        with closing(self.connect()) as db, db:
            if source_id is None:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT id FROM sources WHERE kind=? AND location=? ORDER BY id LIMIT 1", (kind, location)
                ).fetchone()
                source_id = row[0] if row else None
            if source_id is None:
                source_id = db.execute(
                    "INSERT INTO sources(name, kind, location, position) VALUES (?, ?, ?, (SELECT COALESCE(MAX(position), 0) + 1 FROM sources))", (name, kind, location)
                ).lastrowid
            else:
                if not db.execute(
                    "UPDATE sources SET name=?, kind=?, location=? WHERE id=?",
                    (name, kind, location, source_id),
                ).rowcount:
                    raise ValueError("The source was removed")
                # Preserve row identities when an M3U provider rotates a stream URL.
                incoming = {channel.key for channel in channels}
                tvg_counts = Counter(channel.tvg_id for channel in channels)
                previous = {}
                previous_keys = set()
                for identifier, key, tvg_id in db.execute(
                    "SELECT id, provider_key, json_extract(content, '$.tvg_id') FROM channels WHERE source=?",
                    (source_id,),
                ):
                    previous.setdefault(tvg_id, []).append((identifier, key))
                    previous_keys.add(key)
                from .backup import provider_identity

                restored_keys = {channel.key: provider_identity(channel.key, asdict(channel)) for channel in channels}
                restored_counts = Counter(restored_keys.values())
                for channel in channels:
                    if channel.key in previous_keys:
                        continue
                    restored = restored_keys[channel.key]
                    if (restored != channel.key and restored in previous_keys
                            and restored not in incoming and restored_counts[restored] == 1):
                        db.execute("UPDATE channels SET provider_key=? WHERE source=? AND provider_key=?",
                                   (channel.key, source_id, restored))
                        previous_keys.remove(restored)
                        previous_keys.add(channel.key)
                        continue
                    matches = previous.get(channel.tvg_id, [])
                    if channel.tvg_id and tvg_counts[channel.tvg_id] == 1 and len(matches) == 1:
                        identifier, old_key = matches[0]
                        if old_key in previous_keys and old_key not in incoming:
                            db.execute("UPDATE channels SET provider_key=? WHERE id=?", (channel.key, identifier))
                            previous_keys.remove(old_key)
                            previous_keys.add(channel.key)
                db.execute("UPDATE channels SET active=0 WHERE source=?", (source_id,))
            db.executemany("""
                INSERT INTO channels(source, provider_key, content) VALUES (?, ?, ?)
                ON CONFLICT(source, provider_key) DO UPDATE SET content=excluded.content, active=1
            """, ((source_id, channel.key, json.dumps(asdict(channel), ensure_ascii=False))
                  for channel in channels))
            db.execute(
                "DELETE FROM channels WHERE source=? AND active=0 AND favorite=0 AND watched IS NULL AND playback='{}'",
                (source_id,),
            )
            db.execute("""
                UPDATE sources SET format=COALESCE(?,format), expected=COALESCE(?,expected),
                    headers=COALESCE(?,headers), updated=?, error='', skipped=? WHERE id=?
            """, (format_, expected, json.dumps(headers) if headers is not None else None, time.time(), skipped, source_id))
        return source_id

    def playlists(self):
        with closing(self.connect()) as db:
            rows = db.execute("""
                SELECT id, name, kind, location, format, expected, headers, updated, error,
                    (SELECT COUNT(*) FROM channels WHERE source=sources.id AND active=1), skipped, favorite
                FROM sources ORDER BY position,id
            """).fetchall()
        return [Source(*row[:6], json.loads(row[6]), *row[7:]) for row in rows]

    def rename(self, identifier, name):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE sources SET name=? WHERE id=?", (name, identifier))

    def source_error(self, identifier, error):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE sources SET error=? WHERE id=?", (error, identifier))

    def move(self, identifier, offset):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            ids = [row[0] for row in db.execute("SELECT id FROM sources ORDER BY position,id")]
            if identifier not in ids:
                return
            current = ids.index(identifier)
            target = current + offset
            if 0 <= target < len(ids):
                ids[current], ids[target] = ids[target], ids[current]
                db.executemany("UPDATE sources SET position=? WHERE id=?", enumerate(ids, 1))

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

    def _favorite_ids(self, db):
        # Existing favorite=1 rows sort by ID until the user reorders them.
        return [row[0] for row in db.execute(
            "SELECT id FROM channels WHERE favorite>0 AND active=1 ORDER BY favorite,id"
        )]

    def favorites(self):
        with closing(self.connect()) as db:
            return self._favorite_ids(db)

    def toggle_favorite(self, channel_id):
        with closing(self.connect()) as db, db:
            db.execute("""
                UPDATE channels SET favorite=CASE WHEN favorite>0 THEN 0
                    ELSE (SELECT COALESCE(MAX(favorite),0)+1 FROM channels) END
                WHERE id=? AND active=1
            """, (channel_id,))

    def move_favorite(self, channel_id, offset):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            identifiers = self._favorite_ids(db)
            if channel_id not in identifiers:
                return
            current = identifiers.index(channel_id)
            target = current + offset
            if 0 <= target < len(identifiers):
                identifiers.insert(target, identifiers.pop(current))
                db.executemany("UPDATE channels SET favorite=? WHERE id=?", enumerate(identifiers, 1))

    def toggle_playlist_favorite(self, source_id):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE sources SET favorite=NOT favorite WHERE id=?", (source_id,))

    def playback(self, channel_id):
        with closing(self.connect()) as db:
            row = db.execute("SELECT playback FROM channels WHERE id=?", (channel_id,)).fetchone()
        return json.loads(row[0]) if row else {}

    def set_playback(self, channel_id, option, value):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE channels SET playback=json_set(playback, ?, ?) WHERE id=?",
                       (f"$.{option}", value, channel_id))

    def watched(self, channel_id):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE channels SET watched=? WHERE id=?", (time.time(), channel_id))
