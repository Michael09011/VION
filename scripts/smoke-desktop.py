from argparse import ArgumentParser, Namespace
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import tempfile
from datetime import datetime, timedelta
import sys
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from vion.desktop import Desktop, SourceTask
from vion.library import Library
from vion.guide_ui import GuideTask
parser = ArgumentParser(description="Verify the VION desktop with synthetic HTTP media")
parser.add_argument("media_dir", type=Path)
parser.add_argument("screenshot", nargs="?", type=Path)
parser.add_argument("--software", action="store_true", help="verify software decoding on a development host")
parser.add_argument("--reconnect", action="store_true", help="return a 404 for the first stream request")
arguments = parser.parse_args()
media_dir = arguments.media_dir.resolve()
if not (media_dir / "hevc.ts").is_file():
    raise SystemExit("MEDIA_DIR must contain hevc.ts")
class FlakyHandler(SimpleHTTPRequestHandler):
    failed = False

    def do_GET(self):
        if arguments.reconnect and not type(self).failed:
            type(self).failed = True
            self.send_error(404, "Simulated missing stream")
        else:
            super().do_GET()

server = ThreadingHTTPServer(
    ("127.0.0.1", 0), partial(FlakyHandler, directory=str(media_dir)),
)
Thread(target=server.serve_forever, daemon=True).start()
root = tempfile.TemporaryDirectory()
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, root.name)
surface = QSurfaceFormat()
surface.setVersion(3, 2)
surface.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
QSurfaceFormat.setDefaultFormat(surface)
app = QApplication([])
app.setOrganizationName("VIONSmoke")
app.setApplicationName("VIONSmoke")
QSettings().setValue("updates/automatic", False)
library = Library(Path(root.name) / "test.sqlite3")
playlist = Path(root.name) / "feed.m3u"
playlist.write_text(
    '#EXTM3U\n#EXTINF:-1 group-title="Local",Synthetic HEVC\n'
    f"http://127.0.0.1:{server.server_port}/hevc.ts\n"
)
window = Desktop([], Namespace(decoder="no" if arguments.software else None, probe=False), library)
window.show()
job = SourceTask(library, "Fixture", "local", str(playlist), None)
now = datetime.now().astimezone()
xmltv = Path(root.name) / "guide.xml"
xmltv.write_text(
    '<tv><channel id="fixture"><display-name>Synthetic HEVC</display-name></channel>'
    f'<programme channel="fixture" start="{now - timedelta(minutes=15):%Y%m%d%H%M%S %z}"'
    f' stop="{now + timedelta(minutes=15):%Y%m%d%H%M%S %z}">'
    '<title>Fixture programme</title></programme></tv>'
)
guide_job = GuideTask(window.guide, ("Fixture", str(xmltv), False, 10, None))
guides = []
guide_job.result.complete.connect(lambda guide, error: guides.append((guide, error)))
window.pool.start(guide_job)
received = []
job.result.complete.connect(lambda source, error: received.append((source, error)))
window.pool.start(job)

def verify():
    try:
        assert received == [(1, None)], received
        assert guides == [(1, None)], guides
        window.select("Channels")
        assert window.list.count() == 1
        window.search.setText("unknown")
        assert window.list.count() == 0
        window.search.setText("HEVC")
        window.list.setCurrentRow(0)
        rect = window.list.visualItemRect(window.list.currentItem())
        QTest.mouseClick(window.list.viewport(), Qt.MouseButton.LeftButton,
                         pos=window.channel_delegate.favorite_rect(rect).center())
        QApplication.processEvents()
        window.select("Favorites")
        assert window.list.count() == 1
        assert "Fixture" in window.list.item(0).toolTip()
        window.activate(library.entries()[0].id)
        QTimer.singleShot(5300 if arguments.reconnect else 2300, playback)
    except Exception as error:
        fail(error)

def playback():
    try:
        assert window.playback_started, window.state
        assert window.retries == int(arguments.reconnect), window.retries
        assert window.state["hwdec"] == ("no" if arguments.software else "videotoolbox-copy"), window.state
        assert library.entries()[0].watched
        assert window.programme.text() == "Now  Fixture programme"
        assert 45 <= window.programme_progress.value() <= 55
        frame = window.video.grabFramebuffer()
        assert len({frame.pixel(x, frame.height() // 2)
                    for x in range(20, frame.width(), 50)}) > 1
        if arguments.screenshot:
            assert window.grab().save(str(arguments.screenshot))
        window.select("Recent")
        assert window.list.count() == 1
        window.close()
        print("Desktop import, search, favorite, actual HEVC output, recent history and cleanup passed")
    except Exception as error:
        fail(error)

def fail(error):
    print(repr(error), file=sys.stderr)
    window.close()
    app.exit(1)

QTimer.singleShot(700, verify)
status = app.exec()
server.shutdown()
server.server_close()
root.cleanup()
sys.exit(status)
