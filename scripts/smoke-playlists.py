"""Exercise the playlist editor and native player with three external fixtures."""
from argparse import ArgumentParser, Namespace
from pathlib import Path
import sys
import tempfile
import time

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from vion.desktop import Desktop
from vion.library import Library

parser = ArgumentParser(description=__doc__)
parser.add_argument("japan")
parser.add_argument("korea")
parser.add_argument("json_file", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--unavailable-json")
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)

temporary = tempfile.TemporaryDirectory()
root = Path(temporary.name)
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(root))
settings_format = QSurfaceFormat()
settings_format.setVersion(3, 2)
settings_format.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
QSurfaceFormat.setDefaultFormat(settings_format)
app = QApplication([sys.argv[0]])
app.setOrganizationName("VION021QA")
app.setApplicationName("VION021QA")
settings = QSettings()
settings.setValue("language", "ko")
settings.setValue("logos", True)
library = Library(root / "library.sqlite3")
window = Desktop([], Namespace(decoder=None, probe=False), library)
window.resize(1280, 760)
window.show()
source_specs = [
    ("Japan M3U", "remote", args.japan),
    ("Korea M3U", "remote", args.korea),
    ("JP JSON", "local", str(args.json_file.resolve())),
]


def guarded(callback):
    try:
        callback()
    except Exception as error:
        print(f"Playlist integration failed: {error!r}", file=sys.stderr)
        window.close()
        app.exit(1)


def await_condition(predicate, done, *, limit=28):
    deadline = time.monotonic() + limit

    def poll():
        if predicate():
            guarded(done)
        elif time.monotonic() >= deadline:
            guarded(lambda: fail("Timed out waiting for " + done.__name__))
        else:
            QTimer.singleShot(100, lambda: guarded(poll))

    QTimer.singleShot(100, lambda: guarded(poll))


def fail(message):
    raise RuntimeError(message)


def snapshot(name):
    assert window.grab().save(str(args.output / f"VION-0.2.1-{name}.png"))


def edit(name, kind, address):
    window.add_playlist()
    page = window.playlist_page
    page.kind.setCurrentIndex(page.kind.findData(kind))
    page.location.setText(address)
    page.name.setText(name)
    if kind == "local":
        snapshot("editor")
    page.save()


def next_source():
    if not source_specs:
        verify()
        return
    name, kind, address = source_specs.pop(0)
    edit(name, kind, address)

    def saved():
        assert any(source.name == name for source in library.playlists()), window.playlist_page.error.text()
        next_source()

    await_condition(lambda: not window.pending_sources, saved)


def verify():
    sources = {source.name: source for source in library.playlists()}
    assert len(sources) == 3
    assert set(source.format for source in sources.values()) == {"json", "m3u"}
    assert all(source.count for source in sources.values())
    window.sources()
    snapshot("management")
    japan, korea, local = (sources[name] for name in ("Japan M3U", "Korea M3U", "JP JSON"))
    window.select_source(korea.id)
    assert window.list.count() == korea.count
    window.search.setText("does-not-match")
    assert window.list.count() == 0
    window.search.clear()
    if window.category.count() > 1:
        window.category.setCurrentIndex(1)
        assert 0 < window.list.count() <= korea.count
        window.category.setCurrentIndex(0)
    window.select("Channels")
    assert window.list.count() == sum(source.count for source in sources.values())
    window.select_source(local.id)
    assert window.list.count() == local.count == 58
    entry = next(row for row in window.entries if row.source_id == local.id and row.channel.name == "NTV HD")
    library.toggle_favorite(entry.id)
    window.reload()
    assert next(row.favorite for row in window.entries if row.id == entry.id)
    window.select_source(japan.id)
    row = next(row for row in window.entries if row.source_id == japan.id and row.channel.name == "Nippon TV")
    window.activate(row.id)

    def playing():
        result = window.state or {}
        assert not result.get("engine_error"), result
        image = window.video.grabFramebuffer()
        colors = {image.pixel(x, image.height() // 2) for x in range(20, image.width(), 35)}
        assert len(colors) > 1
        snapshot("playlists")
        current_start = window.started
        window.select_source(korea.id)
        assert window.started == current_start and window.current == row.id
        assert window.list.count() == korea.count
        window.step(1)
        assert window.playing_source == japan.id and window.current != row.id
        window.refresh_source(japan)

        def refreshed():
            updated = next(source for source in library.playlists() if source.id == japan.id)
            assert not updated.error and updated.count
            library.source_error(japan.id, "HTTP 503")
            assert len([entry for entry in Library(library.path).entries() if entry.source_id == japan.id]) == updated.count
            assert next(entry.favorite for entry in Library(library.path).entries() if entry.id == entry_id)
            library.remove(korea.id)
            assert len(Library(library.path).playlists()) == 2
            window.close()
            print("Three playlists imported and independent; scoped filter, playback continuity, next channel, "
                  "refresh, persistence and deletion passed", flush=True)

        entry_id = entry.id
        await_condition(lambda: not window.pending_sources, refreshed)

    await_condition(lambda: window.playback_started or bool((window.state or {}).get("engine_error")), playing)


def first():
    if not args.unavailable_json:
        next_source()
        return
    edit("Check remote JP JSON", "remote", args.unavailable_json)

    def checked():
        assert not library.playlists()
        assert "HTTP 404" in window.playlist_page.error.text(), window.playlist_page.error.text()
        next_source()

    await_condition(lambda: not window.pending_sources, checked)


QTimer.singleShot(450, lambda: guarded(first))
status = app.exec()
temporary.cleanup()
sys.exit(status)
