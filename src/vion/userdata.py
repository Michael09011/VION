"""Stable profile location and transactional preferences."""
import base64
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from .epg import Guide
from .library import Library

DEFAULT_FILENAME = "library.sqlite3"
PREFERENCES = {
    "language", "theme", "decoder", "auto_epg", "logos", "reconnect", "volume",
    "rail_compact", "channel_panel", "channel_width", "geometry", "last_channel",
    "selected_playlist", "updates/automatic", "updates/previews", "backup/automatic",
}


def encode_setting(value):
    from PySide6.QtCore import QByteArray

    if isinstance(value, QByteArray):
        return {"bytes": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def decode_setting(value):
    from PySide6.QtCore import QByteArray

    if isinstance(value, dict) and set(value) == {"bytes"}:
        return QByteArray(base64.b64decode(value["bytes"], validate=True))
    return value


class Settings:
    def __init__(self, library):
        self.library = library

    def value(self, key, default=None, type=None):
        with closing(self.library.connect()) as db:
            row = db.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
        value = decode_setting(json.loads(row[0])) if row else default
        if type is None:
            return value
        if type is bool and isinstance(value, str):
            return value.lower() not in {"", "false", "0"}
        return type(value) if value is not None else type()

    def setValue(self, key, value):
        with closing(self.library.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO preferences VALUES (?,?)", (key, json.dumps(encode_setting(value))))


def profile_path():
    from PySide6.QtCore import QStandardPaths

    support = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation))
    return support / "VION" / "VION" / DEFAULT_FILENAME


def legacy_profiles(path):
    support = path.parents[2]
    for file in (support / "VION" / DEFAULT_FILENAME,
                 support / "com.vion.player" / DEFAULT_FILENAME,
                 support / "Vion" / DEFAULT_FILENAME):
        if file.is_file() and file != path:
            yield file
    for folder in sorted(support.glob("VION*"), reverse=True):
        if not re.fullmatch(r"VION[- _]v?\d+(?:\.\d+){1,2}", folder.name):
            continue
        for file in (folder / DEFAULT_FILENAME, folder / "VION" / DEFAULT_FILENAME):
            if file.is_file():
                yield file


def open_profile(path, legacy_settings):
    from .backup import automatic_backup, clean_preferences, snapshot
    from .version import VERSION

    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    source = path if path.exists() else next(legacy_profiles(path), None)
    legacy_settings = clean_preferences(legacy_settings)
    previous = None
    if source:
        # Read through SQLite so uncheckpointed WAL transactions are included.
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as old:
            old.execute("BEGIN")
            tables = {row[0] for row in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "profile_meta" in tables:
                version = old.execute("SELECT value FROM profile_meta WHERE key='version'").fetchone()
                previous = version[0] if version else None
                if old.execute("SELECT 1 FROM profile_meta WHERE key='preferences-imported'").fetchone():
                    legacy_settings = {}
            legacy_enabled = legacy_settings.get("backup/automatic", True)
            if "preferences" in tables:
                row = old.execute("SELECT value FROM preferences WHERE key='backup/automatic'").fetchone()
                if row:
                    legacy_enabled = json.loads(row[0])
            if (source != path or previous != VERSION) and legacy_enabled not in (False, "false", "0"):
                automatic_backup(path, snapshot(old, legacy_settings), "upgrade", source_version=previous or "legacy")
            if source != path:
                # SQLite needs a separately openable filename on Windows.
                with tempfile.TemporaryDirectory(prefix="vion-profile-", dir=path.parent) as folder:
                    staged = Path(folder) / DEFAULT_FILENAME
                    with closing(sqlite3.connect(staged)) as copy:
                        old.backup(copy)
                    try:
                        path.hardlink_to(staged)
                    except FileExistsError:
                        pass

    elif legacy_settings and legacy_settings.get("backup/automatic", True):
        with closing(sqlite3.connect(":memory:")) as empty:
            automatic_backup(path, snapshot(empty, legacy_settings), "upgrade", source_version="legacy")

    library = Library(path, backup_migration=False)
    Guide(library)
    with closing(library.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM profile_meta WHERE key='preferences-imported'").fetchone():
            for key, value in legacy_settings.items():
                db.execute("INSERT OR IGNORE INTO preferences VALUES (?,?)", (key, json.dumps(value)))
            db.execute("INSERT INTO profile_meta VALUES ('preferences-imported','1')")
        db.execute("INSERT OR REPLACE INTO profile_meta VALUES ('version',?)", (VERSION,))
    return library


def legacy_preferences():
    from PySide6.QtCore import QSettings

    values = {}
    # Keep the current organization/application settings authoritative.
    for store in (QSettings("vion", "player"), QSettings()):
        store.sync()
        for key in store.allKeys():
            value = encode_setting(store.value(key))
            try:
                json.dumps(value)
            except (ValueError, TypeError):
                continue
            values[key] = value
    return values
