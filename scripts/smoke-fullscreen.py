"""Check fullscreen compositing and playback continuity using an external fixture."""
from argparse import ArgumentParser, Namespace
from pathlib import Path
import sys
import tempfile
import time
import traceback

from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QMouseEvent, QSurfaceFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from vion.app import channels
from vion.audio import process_output_active
from vion.desktop import Desktop
from vion.library import Library

parser = ArgumentParser(description=__doc__)
source = parser.add_mutually_exclusive_group(required=True)
source.add_argument("--video", type=Path)
source.add_argument("--playlist", type=Path)
parser.add_argument("--channel")
parser.add_argument("--capture", type=Path)
options = parser.parse_args()
if options.playlist:
    items = [item for item in channels(options.playlist)
             if not options.channel or item[0] == options.channel]
    if not items:
        parser.error("Channel not found")
else:
    items = [(options.video.name, str(options.video.resolve()))]

if options.capture:
    options.capture.mkdir(parents=True, exist_ok=True)
temporary = tempfile.TemporaryDirectory()
path = Path(temporary.name)
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(path))
surface = QSurfaceFormat()
surface.setVersion(3, 2)
surface.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
QSurfaceFormat.setDefaultFormat(surface)
app = QApplication([sys.argv[0]])
app.setOrganizationName("VION")
app.setApplicationName("VION")
QSettings().setValue("updates/automatic", False)
window = Desktop(items[:1], Namespace(decoder=None, probe=False), Library(path / "library.sqlite3"))
window.show()
normal = {}
full = {}
iteration = 0


def after(milliseconds, fn):
    QTimer.singleShot(milliseconds, lambda: guarded(fn))


def guarded(fn):
    try:
        fn()
    except Exception:
        traceback.print_exc()
        window.close()
        app.exit(1)


def snapshot(name):
    if options.capture:
        assert window.grab().save(str(options.capture / (name + ".png")))


def native_video():
    assert window.video.isValid(), "Qt OpenGL widget became invalid"
    assert window.video.renderer.value == normal["renderer"], "libmpv renderer was replaced"
    assert window.video.context() == normal["context"], "OpenGL context was replaced"
    assert window.started == normal["started"], "Playback was restarted"
    assert window.retries == 0 and not window.state.get("engine_error"), window.state
    assert window.engine.property("hwdec-current") == "videotoolbox-copy", window.state
    video_position = float(window.engine.property("time-pos"))
    audio_position = float(window.engine.property("audio-pts"))
    assert video_position > normal["video_pos"], (video_position, normal["video_pos"])
    assert audio_position > normal["audio_pos"], (audio_position, normal["audio_pos"])
    assert process_output_active() is not False, "CoreAudio output became inactive"
    normal["video_pos"], normal["audio_pos"] = video_position, audio_position


def show_controls(offset=0):
    point = QPoint(70 + offset, 80)
    global_point = window.video.mapToGlobal(point)
    event = QMouseEvent(QEvent.Type.MouseMove, QPointF(point), QPointF(global_point),
                        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    app.sendEvent(window.video, event)


def start():
    if not window.playback_started or not (window.state or {}).get("hwdec"):
        assert not (window.state or {}).get("engine_error"), window.state
        assert time.monotonic() < deadline, "Playback never started"
        after(180, start)
        return
    if not options.playlist:
        window.engine.command("set", "video-aspect-override", "4:3")
    after(450, enter)


def enter():
    if not normal:
        normal.update(
            renderer=window.video.renderer.value, context=window.video.context(), started=window.started,
            video_pos=float(window.engine.property("time-pos")), audio_pos=float(window.engine.property("audio-pts")),
            margins=window.player_body.contentsMargins(), spacing=window.player_body.spacing(),
            controls_index=window.player_body.indexOf(window.controls), aspect=window.engine.property("video-aspect-override"),
            size=window.size(), sizes=window.split.sizes(),
            panels=(window.navigation.isVisible(), window.browser.isVisible()),
        )
        snapshot("fullscreen-normal")
    window.fullscreen()
    after(1100, visible)


def visible():
    assert window.isFullScreen() and window.fullscreen_state
    assert window.player_body.contentsMargins().isNull() and window.player_body.spacing() == 0
    assert window.player_body.indexOf(window.controls) == -1, "Overlay still consumes video layout space"
    assert window.video.size() == window.centralWidget().size() == window.screen().geometry().size(), (
        window.video.size(), window.centralWidget().size(), window.screen().geometry(),
    )
    assert window.video.mapTo(window.centralWidget(), QPoint()) == QPoint()
    aspect_override = window.engine.property("video-aspect-override")
    assert aspect_override == "no" or float(aspect_override) <= 0, (
        aspect_override, window.engine.property("options/video-aspect-override"),
        window.fullscreen_state.video_options,
    )
    native_video()
    show_controls(25 * iteration)
    assert window.controls.isVisible()
    assert window.video.cursor().shape() != Qt.CursorShape.BlankCursor
    assert window.controls.geometry().intersects(window.video_stack.geometry())
    image = window.video.grabFramebuffer()
    assert image.size() == window.video.size() * window.video.devicePixelRatioF()
    full.update(geometry=window.video.geometry(), size=image.size(), dpr=window.video.devicePixelRatioF())
    assert len({image.pixel(x, image.height() // 2) for x in range(20, image.width(), 29)}) > 1
    snapshot("fullscreen-overlay")
    if iteration == 1:
        window.playback_popup.popup(window.controls.mapToGlobal(QPoint(20, 0)))
        assert window.playback_popup.isVisible()
    after(3300, hidden)


def hidden():
    assert not window.playback_popup.isVisible(), "Playback menu remained visible after timeout"
    assert not window.controls.isVisible() and window.video.cursor().shape() == Qt.CursorShape.BlankCursor
    assert window.video.geometry() == full["geometry"]
    image = window.video.grabFramebuffer()
    assert image.size() == full["size"]
    aspect = float(window.engine.property("video-out-params/aspect"))
    if abs(aspect - image.width() / image.height()) > 0.03:
        assert all(image.pixel(x, y) & 0xFFFFFF == 0
                   for x, y in ((4, 4), (image.width() - 5, 4), (4, image.height() - 5),
                                (image.width() - 5, image.height() - 5))), "Letterboxing is not black"
    native_video()
    snapshot("fullscreen-hidden")
    show_controls(12 + 25 * iteration)
    assert window.controls.isVisible() and window.video.geometry() == full["geometry"]
    QTest.keyClick(window.video, Qt.Key.Key_Escape)
    after(1150, restored)


def restored():
    global iteration
    assert not window.isFullScreen() and window.fullscreen_state is None
    assert window.player_body.contentsMargins() == normal["margins"]
    assert window.player_body.spacing() == normal["spacing"]
    assert window.player_body.indexOf(window.controls) == normal["controls_index"]
    assert (window.navigation.isVisible(), window.browser.isVisible()) == normal["panels"]
    assert window.engine.property("video-aspect-override") == normal["aspect"]
    assert window.video.cursor().shape() != Qt.CursorShape.BlankCursor
    assert window.size() == normal["size"], (window.size(), normal["size"])
    assert window.split.sizes() == normal["sizes"], (window.split.sizes(), normal["sizes"])
    native_video()
    iteration += 1
    if iteration < 3:
        after(450, enter)
    else:
        print(f"{items[0][0]}: three fullscreen/ESC cycles, cursor and overlay timeout, "
              f"restored three-pane layout, original stream and CoreAudio; "
              f"Retina framebuffer {full['size'].width()}×{full['size'].height()} at {full['dpr']}×", flush=True)
        window.close()


def timeout():
    window.close()
    app.exit(2)


deadline = time.monotonic() + 18
after(350, start)
QTimer.singleShot(40_000, timeout)
status = app.exec()
temporary.cleanup()
sys.exit(status)
