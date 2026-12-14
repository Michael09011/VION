"""Portable, credential-free VION snapshots and atomic restore."""
import base64
from collections import Counter
from contextlib import closing
from dataclasses import asdict, fields
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import unquote, urlsplit

from .playlist import Channel
from .userdata import PREFERENCES
from .version import VERSION

SCHEMA = 1
MAX_BACKUP = 128 * 1024 * 1024
TABLES = {
    "sources": "id name kind location format expected headers updated error position skipped favorite".split(),
    "channels": "id source provider_key content active favorite watched playback".split(),
    "epg_source": "id name location remote priority updated".split(),
    "epg_label": "source station label".split(),
    "epg_programme": "source station start stop title description".split(),
    "epg_mapping": "channel source station".split(),
}
SOURCE_DEFAULTS = dict(format="", expected="auto", headers="{}", updated=None, error="", position=0, skipped=0, favorite=0)
CHANNEL_DEFAULTS = dict(active=1, favorite=0, watched=None, playback="{}")
PLAYBACK_VALUES = {
    "aspect": re.compile(r"no|16:9|4:3"),
    "vid": re.compile(r"auto|no|[1-9][0-9]{0,8}"),
    "aid": re.compile(r"auto|no|[1-9][0-9]{0,8}"),
    "sid": re.compile(r"auto|no|[1-9][0-9]{0,8}"),
}


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def endpoint(value):
    """Remove URL credentials and exclude common authenticated path formats."""
    raw = value.partition("|")[0]
    if not raw or "://" not in raw:
        return raw
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return ""
    parts = unquote(parsed.path).lower().split("/")
    # Xtream-style login paths, path tokens and signed CDN endpoints.
    if (len(parts) >= 5 and parts[1] in {"live", "movie", "series"}
            or any(part in {"token", "auth", "password", "secret", "signature", "cookie", "drm", "license"}
                   for part in parts[:-1])
            or any(re.search(r"(token|auth|pass(word)?|secret|signature|cookie|drm|license)[=:]", part)
                   or re.fullmatch(r"[a-z0-9_-]{24,}", part) for part in parts)):
        return ""
    return parsed._replace(netloc=parsed.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()


def playback_values(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid playback settings")
    return {key: item for key, item in value.items()
            if key in PLAYBACK_VALUES and isinstance(item, str) and PLAYBACK_VALUES[key].fullmatch(item)}


def clean_channel(content):
    channel = asdict(Channel(**{field.name: content[field.name] for field in fields(Channel) if field.name in content}))
    for key in ("url", "logo"):
        channel[key] = endpoint(channel[key])
    channel["headers"] = {}
    return channel


def provider_identity(key, channel):
    clean = endpoint(key)
    if clean == key:
        return key
    safe_identity = [clean, channel.get("name", ""), channel.get("tvg_id", "")]
    return "vion-redacted-" + sha256(json_bytes(safe_identity)).hexdigest()


def clean_preferences(values):
    result = {}
    for key, value in values.items():
        if key not in PREFERENCES:
            continue
        if key == "geometry":
            if isinstance(value, dict) and set(value) == {"bytes"} and isinstance(value["bytes"], str):
                if len(value["bytes"]) <= 4096:
                    base64.b64decode(value["bytes"], validate=True)
                    result[key] = value
        elif key in {"language", "theme", "decoder"}:
            allowed = {
                "language": {"en", "ko", "ja"},
                "theme": {"Dark", "Light", "System"},
                "decoder": {"no", "videotoolbox", "videotoolbox-copy", "d3d11va-copy", "hardware-only"},
            }
            if isinstance(value, str) and value in allowed[key]:
                result[key] = value
        elif key in {"volume", "channel_width", "last_channel", "selected_playlist"}:
            if isinstance(value, str) and re.fullmatch(r"[0-9]{1,18}", value):
                value = int(value)
            maximum = {"volume": 100, "channel_width": 32767}.get(key, 2**63 - 1)
            if type(value) is int and 0 <= value <= maximum:
                result[key] = value
        elif type(value) is bool:
            result[key] = value
        elif isinstance(value, str) and value.lower() in {"true", "false", "1", "0"}:
            result[key] = value.lower() in {"true", "1"}
    return result


def snapshot(db, legacy_settings=None, *, source_id=None):
    payload = {"tables": {}, "preferences": {}}
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    preference_values = dict(legacy_settings or {})
    if "preferences" in tables:
        preference_values.update((key, json.loads(value)) for key, value in db.execute("SELECT key,value FROM preferences"))
    if source_id is None:
        payload["preferences"] = clean_preferences(preference_values)
    previous_factory = db.row_factory
    db.row_factory = sqlite3.Row
    try:
        for table in TABLES:
            rows = []
            payload["tables"][table] = rows
            if table not in tables:
                continue
            if source_id is not None and table not in {"sources", "channels"}:
                continue
            order = {"sources": " ORDER BY position,id", "channels": " ORDER BY favorite,id",
                     "epg_source": " ORDER BY priority,id"}.get(table, "")
            if table == "sources" and "position" not in {row[1] for row in db.execute("PRAGMA table_info(sources)")}:
                order = " ORDER BY id"
            for record in db.execute(f"SELECT * FROM {table}{order}"):
                row = {key: record[key] for key in TABLES[table] if key in record.keys()}
                if table == "sources":
                    if source_id is not None and row["id"] != source_id:
                        continue
                    row = SOURCE_DEFAULTS | row
                    if row["kind"] != "local":
                        row["location"] = endpoint(row["location"])
                    row.update(headers="{}", error="")
                elif table == "channels":
                    if source_id is not None and row["source"] != source_id:
                        continue
                    row = CHANNEL_DEFAULTS | row
                    channel = clean_channel(json.loads(row["content"]))
                    row["provider_key"] = provider_identity(row["provider_key"], channel)
                    channel["key"] = row["provider_key"]
                    row.update(content=json_bytes(channel).decode(),
                               playback=json_bytes(playback_values(json.loads(row["playback"]))).decode())
                elif table == "epg_source" and row["remote"]:
                    row["location"] = endpoint(row["location"])
                rows.append(row)
    finally:
        db.row_factory = previous_factory
    return payload


def write_backup(path, payload, *, source_version=None, kind="profile"):
    document = dict(format="VION", schema=SCHEMA, kind=kind, app_version=VERSION,
                    created=datetime.now(timezone.utc).isoformat(), payload=payload)
    if source_version:
        document["source_version"] = source_version
    data = json_bytes(document | {"sha256": sha256(json_bytes(document)).hexdigest()})
    if len(data) > MAX_BACKUP:
        raise ValueError("Backup is too large")
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        pending = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def read_backup(path):
    with Path(path).open("rb") as file:
        raw = file.read(MAX_BACKUP + 1)
    if len(raw) > MAX_BACKUP:
        raise ValueError("Backup is too large")
    document = json.loads(raw)
    if not isinstance(document, dict) or document.get("format") != "VION" or document.get("schema") != SCHEMA:
        raise ValueError("Unsupported backup format")
    checksum = document.pop("sha256", None)
    if not isinstance(checksum, str) or not hmac.compare_digest(checksum, sha256(json_bytes(document)).hexdigest()):
        raise ValueError("Invalid backup checksum")
    if document.get("kind") not in {"profile", "playlist"}:
        raise ValueError("Invalid backup kind")
    datetime.fromisoformat(document["created"])
    payload = document["payload"]
    tables = payload["tables"]
    preferences = clean_preferences(payload["preferences"])
    if set(tables) != set(TABLES) or any(not isinstance(rows, list) for rows in tables.values()):
        raise ValueError("Invalid backup tables")
    for table, rows in tables.items():
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(TABLES[table]):
                raise ValueError("Invalid backup row")
            if any(not isinstance(value, (str, int, float, type(None))) for value in row.values()):
                raise ValueError("Invalid backup value")
            for key in set(row) & {"id", "source", "channel"}:
                if type(row[key]) is not int or row[key] <= 0:
                    raise ValueError("Invalid backup identifier")
        if "id" in TABLES[table] and len({row["id"] for row in rows}) != len(rows):
            raise ValueError("Duplicate backup identifier")
    for row in tables["sources"]:
        if row["kind"] not in {"local", "remote", "direct"}:
            raise ValueError("Invalid playlist source")
        row["headers"], row["error"] = "{}", ""
        if row["kind"] != "local":
            row["location"] = endpoint(row["location"])
    for row in tables["channels"]:
        channel = clean_channel(json.loads(row["content"]))
        row["provider_key"] = provider_identity(row["provider_key"], channel)
        channel["key"] = row["provider_key"]
        row["content"] = json_bytes(channel).decode()
        row["playback"] = json_bytes(playback_values(json.loads(row["playback"]))).decode()
    for row in tables["epg_source"]:
        if row["remote"]:
            row["location"] = endpoint(row["location"])
    if document["kind"] == "playlist" and (len(tables["sources"]) != 1 or any(tables[t] for t in TABLES if t.startswith("epg_"))):
        raise ValueError("Invalid playlist backup")
    return document["kind"], {"tables": tables, "preferences": preferences}


def backup_folder(path):
    return Path(path).parent / "Backups"


def automatic_backup(path, payload, reason, *, source_version=None):
    folder = backup_folder(path)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    write_backup(folder / f"auto-{stamp}-{reason}.vionbackup", payload, source_version=source_version)
    for old in sorted(folder.glob("auto-*.vionbackup"), reverse=True)[5:]:
        old.unlink(missing_ok=True)


def export_backup(library, path, *, source_id=None):
    with closing(library.connect()) as db:
        db.execute("BEGIN")
        data = snapshot(db, source_id=source_id)
    if source_id is not None and not data["tables"]["sources"]:
        raise ValueError("Playlist no longer exists")
    write_backup(path, data, kind="playlist" if source_id is not None else "profile")


def insert(db, table, row, *, ignore=False):
    fields_ = list(row)
    clause = " ON CONFLICT DO NOTHING" if ignore else ""
    return db.execute(
        f"INSERT INTO {table} ({','.join(fields_)}) VALUES ({','.join('?' for _ in fields_)}){clause}",
        tuple(row.values()),
    ).lastrowid


def merge_sources(db, table, rows, *, replace_all):
    matches = {}
    for identifier, kind, location, name in db.execute(
        "SELECT id,kind,location,name FROM sources" if table == "sources"
        else "SELECT id,remote,location,name FROM epg_source"
    ):
        key = (kind, location if kind in ("local", 0) else endpoint(location))
        matches.setdefault(key, {})[name] = identifier
    counts = Counter(
        (row["kind"] if table == "sources" else row["remote"], row["location"]) for row in rows
    )
    result = {}
    for saved in rows:
        row = saved.copy()
        old = row.pop("id")
        kind = row["kind"] if table == "sources" else row["remote"]
        location = row["location"]
        key = (kind, location)
        named = matches.setdefault(key, {})
        identifier = named.get(row["name"])
        if identifier is None and location and len(named) == counts[key] == 1:
            identifier = next(iter(named.values()))
        if identifier is None:
            if replace_all:
                row["id"] = old
            if table == "sources" and not replace_all:
                row["position"] = db.execute("SELECT COALESCE(MAX(position),0)+1 FROM sources").fetchone()[0]
            identifier = named[row["name"]] = insert(db, table, row)
        elif table == "sources" and row["favorite"]:
            db.execute("UPDATE sources SET favorite=1 WHERE id=?", (identifier,))
        result[old] = identifier
    return result


def merge_channels(db, rows, source_ids, *, replace_all):
    existing = {}
    tvg = {}
    for identifier, source, key, raw in db.execute("SELECT id,source,provider_key,content FROM channels"):
        channel = json.loads(raw)
        existing.setdefault((source, provider_identity(key, channel)), identifier)
        if channel.get("tvg_id"):
            tvg.setdefault((source, channel["tvg_id"]), []).append(identifier)
    hits = Counter((source_ids[row["source"]], json.loads(row["content"])["tvg_id"]) for row in rows)
    result = {}
    rank = db.execute("SELECT COALESCE(MAX(favorite),0) FROM channels").fetchone()[0]
    for saved in rows:
        row = saved.copy()
        old = row.pop("id")
        row["source"] = source_ids[row["source"]]
        key = (row["source"], row["provider_key"])
        identifier = existing.get(key)
        tvg_key = (row["source"], json.loads(row["content"])["tvg_id"])
        candidates = tvg.get(tvg_key, [])
        if identifier is None and tvg_key[1] and hits[tvg_key] == 1 and len(candidates) == 1:
            identifier = candidates[0]
        if identifier is None:
            if replace_all:
                row["id"] = old
            elif row["favorite"]:
                rank += 1
                row["favorite"] = rank
            identifier = insert(db, "channels", row)
        else:
            if row["favorite"]:
                rank += 1
                db.execute("UPDATE channels SET favorite=CASE WHEN favorite=0 THEN ? ELSE favorite END WHERE id=?", (rank, identifier))
            if row["watched"] is not None:
                db.execute("UPDATE channels SET watched=MAX(COALESCE(watched,?),?) WHERE id=?",
                           (row["watched"], row["watched"], identifier))
            db.execute("UPDATE channels SET playback=json_patch(?,playback), active=MAX(active,?) WHERE id=?",
                       (row["playback"], row["active"], identifier))
        existing[key] = identifier
        result[old] = identifier
    return result


def restore(library, payload, *, replace_all=False):
    tables = payload["tables"]
    with closing(library.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if replace_all:
            automatic_backup(library.path, snapshot(db), "before-replace")
            db.execute("DELETE FROM sources")
            db.execute("DELETE FROM epg_source")
            db.executemany("DELETE FROM preferences WHERE key=?", ((key,) for key in PREFERENCES))
        sources = merge_sources(db, "sources", tables["sources"], replace_all=replace_all)
        channels = merge_channels(db, tables["channels"], sources, replace_all=replace_all)
        guides = merge_sources(db, "epg_source", tables["epg_source"], replace_all=replace_all)
        for table in ("epg_label", "epg_programme", "epg_mapping"):
            for saved in tables[table]:
                row = saved | {"source": guides[saved["source"]]}
                if table == "epg_mapping":
                    row["channel"] = channels[row["channel"]]
                if table == "epg_label" and db.execute(
                    "SELECT 1 FROM epg_label WHERE source=? AND station=? AND label=?",
                    (row["source"], row["station"], row["label"]),
                ).fetchone():
                    continue
                insert(db, table, row, ignore=True)
        for key, value in payload["preferences"].items():
            if key in {"selected_playlist", "last_channel"}:
                lookup = sources if key == "selected_playlist" else channels
                value = lookup.get(int(value))
                if value is None:
                    continue
            db.execute("INSERT OR IGNORE INTO preferences VALUES (?,?)", (key, json.dumps(value)))


def remove_playlist(library, source_id, *, backup):
    with closing(library.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if backup:
            automatic_backup(library.path, snapshot(db), "before-delete")
        db.execute("DELETE FROM sources WHERE id=?", (source_id,))
