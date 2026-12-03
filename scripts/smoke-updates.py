"""Check About UI and release states while a synthetic video is playing."""
from argparse import ArgumentParser, Namespace
from pathlib import Path
import sys
import tempfile
import time
import traceback

import httpx
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from vion.desktop import Desktop
from vion.library import Library
from vion.releases import fetch_release
from vion.version import APP_NAME, RELEASES_URL, VERSION

parser = ArgumentParser(description=__doc__)
parser.add_argument("video", type=Path)
parser.add_argument("screenshot", type=Path)
args = parser.parse_args()
args.screenshot.parent.mkdir(parents=True, exist_ok=True)
temporary = tempfile.TemporaryDirectory()
root = Path(temporary.name)
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(root))
surface = QSurfaceFormat()
surface.setVersion(3, 2)
surface.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
QSurfaceFormat.setDefaultFormat(surface)
app = QApplication([sys.argv[0]])
app.setOrganizationName(APP_NAME)
app.setApplicationName(APP_NAME)
QSettings().setValue("updates/automatic", False)
window = Desktop([("Synthetic HEVC", str(args.video.resolve()))],
                 Namespace(decoder=None, probe=False), Library(root / "library.sqlite3"))
window.show()
menu = window.about_menu
updates = menu.updates
stages = iter(("live", "equal", "update", "offline", "preview", "limited"))
stage = None
notices = []
updates.available.connect(lambda release: notices.append(release.tag))


def check(previews):
    if stage == "live":
        return fetch_release(previews)
    time.sleep(0.4)

    def reply(request):
        if stage == "offline":
            raise httpx.ConnectError("Offline test", request=request)
        if stage == "limited":
            return httpx.Response(429, headers={"Retry-After": "120"})
        tag = {"equal": f"v{VERSION}", "update": "v0.2.4", "preview": "v0.3.0-beta.2"}[stage]
        name = f"VION-{tag[1:]}-arm64.dmg"
        release = {
            "tag_name": tag, "draft": False, "prerelease": stage == "preview",
            "body": "# Changes\n\nRelease notes for a simulated GitHub response.",
            "assets": [{"name": name, "state": "uploaded",
                        "browser_download_url": f"{RELEASES_URL}/download/{tag}/{name}"}],
        }
        return httpx.Response(200, json=[release] if previews else release)

    return fetch_release(previews, transport=httpx.MockTransport(reply))


def advance():
    global stage
    stage = next(stages, None)
    if stage is None:
        menu.screen.hide()
        window.close()
        print("About: live/no release, equal, newer, cached offline, prerelease, rate limit; HEVC remained active", flush=True)
        return
    if stage == "preview":
        updates.set_previews(True)
    updates.check(manual=True)


def verify():
    if updates.busy:
        return
    try:
        saved = updates.saved()
        assert saved["checked_at"]
        assert window.engine.property("hwdec-current") == "videotoolbox-copy", window.state
        if stage == "live":
            assert saved["status"] == "no_stable", saved
            updates.set_automatic(True)
            assert updates.timer.isActive() and updates.timer.remainingTime() > 86_000_000
            assert updates.job is None
            updates.set_automatic(False)
            assert not updates.timer.isActive()
        elif stage == "equal":
            assert "matches the latest" in menu.screen.status.text()
        elif stage == "update":
            assert "0.2.4" in menu.screen.latest.text()
            assert menu.screen.download.text() == "Download ARM64 DMG"
            assert menu.screen.notes.toPlainText().startswith("# Changes")
            assert "v0.2.4" in notices
            assert menu.screen.grab().save(str(args.screenshot))
        elif stage == "offline":
            assert "could not be verified" in menu.screen.status.text()
            assert "cached" in menu.screen.latest.text()
        elif stage == "preview":
            assert "0.3.0-beta.2" in menu.screen.latest.text()
            assert "prerelease" in menu.screen.latest.text()
        elif stage == "limited":
            assert "rate limit" in menu.screen.status.text()
            assert saved["retry_at"] > time.time()
        QTimer.singleShot(100, advance)
    except Exception as error:
        print(f"Failed at {stage}: {error!r}", file=sys.stderr)
        traceback.print_exc()
        window.close()
        app.exit(1)


def start():
    if not window.playback_started:
        QTimer.singleShot(100, start)
        return
    menu.show()
    updates.request = check
    updates.changed.connect(lambda: QTimer.singleShot(0, verify))
    advance()


def timeout():
    window.close()
    app.exit(2)


QTimer.singleShot(650, start)
QTimer.singleShot(30_000, timeout)
status = app.exec()
temporary.cleanup()
sys.exit(status)
