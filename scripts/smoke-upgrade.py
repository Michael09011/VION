"""Seed an older frozen app and verify the same profile after replacing VION.app."""
from argparse import ArgumentParser, Namespace
import json
from pathlib import Path
import sys

from PySide6.QtCore import QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from vion.desktop import Desktop
from vion.library import Channel, Library
from vion.version import VERSION

parser = ArgumentParser(description=__doc__)
parser.add_argument("operation", choices=("seed", "verify"))
parser.add_argument("profile", type=Path)
args = parser.parse_args()
args.profile.mkdir(parents=True, exist_ok=True)

QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(args.profile / "preferences"))
surface = QSurfaceFormat()
surface.setVersion(3, 2)
surface.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
QSurfaceFormat.setDefaultFormat(surface)
app = QApplication([sys.argv[0]])
app.setOrganizationName("VION")
app.setApplicationName("VION")
app.setApplicationVersion(VERSION)
standard_path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
settings = QSettings()
library = Library(args.profile / "library.sqlite3")
fingerprint = args.profile / "baseline.json"
if args.operation == "seed":
    assert VERSION == "0.2.1"
    settings.setValue("updates/automatic", False)
    settings.setValue("appearance/fixture", "kept")
    settings.setValue("decoder", "videotoolbox")
    settings.setValue("volume", 47)
    settings.setValue("language", "ja")
    settings.setValue("theme", "Light")
    settings.setValue("reconnect", False)
    settings.setValue("auto_epg", False)
else:
    assert VERSION != "0.2.1"
window = Desktop([], Namespace(decoder=None, probe=False), library)
window.show()


def seed():
    source = library.save("Fixture JSON", "remote", "https://example.test/fixture.json", [
        Channel("first", "Fixture Channel", "https://example.test/fixture.m3u8", epg_id="fixture")
    ], format_="json")
    library.save("Fixture M3U", "local", str(args.profile / "fixture.m3u"), [
        Channel("second", "Other Channel", "https://example.test/other.ts")
    ], format_="m3u")
    entry = next(entry for entry in library.entries() if entry.source_id == source)
    library.toggle_favorite(entry.id)
    library.watched(entry.id)
    xml = args.profile / "guide.xml"
    xml.write_text('<tv><channel id="fixture"><display-name>Fixture Channel</display-name></channel></tv>')
    guide_source = window.guide.save("Sample guide", str(xml), False, 10)
    window.guide.set_mapping(entry.id, guide_source, "fixture")
    settings.setValue("last_channel", entry.id)
    settings.setValue("selected_playlist", source)
    window.resize(1122, 664)
    window.move(103, 83)
    fingerprint.write_text(json.dumps({
        "version": VERSION, "standard_path": standard_path,
        "channel_id": entry.id, "source_id": source,
        "size": [window.width(), window.height()],
        "position": [window.pos().x(), window.pos().y()],
    }))
    window.close()
    settings.sync()
    print(f"Seeded {VERSION} via frozen VION.app", flush=True)


def verify():
    expected = json.loads(fingerprint.read_text())
    assert expected["version"] == "0.2.1"
    assert standard_path == expected["standard_path"]
    sources = library.playlists()
    assert [(item.name, item.kind, item.format) for item in sources] == [
        ("Fixture JSON", "remote", "json"), ("Fixture M3U", "local", "m3u"),
    ]
    entry = next(entry for entry in library.entries() if entry.id == expected["channel_id"])
    assert entry.favorite and entry.watched
    assert window.guide.sources()[0][1] == "Sample guide"
    assert window.guide.resolve(entry)[1:] == ("fixture", "Manual mapping")
    assert settings.value("last_channel", type=int) == entry.id
    assert settings.value("selected_playlist", type=int) == expected["source_id"]
    assert settings.value("appearance/fixture") == "kept"
    assert settings.value("language") == "ja"
    assert settings.value("theme") == "Light"
    assert window.decoder == "videotoolbox"
    assert settings.value("volume", type=int) == 47
    assert not settings.value("reconnect", type=bool)
    assert not settings.value("updates/automatic", type=bool)
    assert [window.width(), window.height()] == expected["size"]
    assert [window.pos().x(), window.pos().y()] == expected["position"]
    window.close()
    print(f"VION.app replaced with {VERSION}; standard location, playlists, EPG mapping, favorites, "
          "recent history, preferences and window geometry retained", flush=True)


def run():
    try:
        (seed if args.operation == "seed" else verify)()
    except Exception as error:
        print(f"Upgrade smoke failure: {error!r}", file=sys.stderr)
        window.close()
        app.exit(1)


QTimer.singleShot(350, run)
sys.exit(app.exec())
