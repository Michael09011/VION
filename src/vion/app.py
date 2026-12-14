"""Native VION playback prototype and repeatable visual probe."""
import argparse
import json
from pathlib import Path
import os
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget

from .audio import process_output_active
from .mpv import AUTO_DECODER, DECODERS, DECODER_FAMILY, WINDOWS, Engine
if WINDOWS:
    from .windows_video import SoftwareVideo as Video
else:
    from .player import Video
from .version import APP_NAME, VERSION


def peak_rss_bytes():
    if WINDOWS:
        return None
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def ensure_windows_runtime(probe):
    from .windows_runtime import fetch_runtime, installed_runtime
    from PySide6.QtWidgets import QMessageBox, QProgressDialog
    from PySide6.QtCore import Qt

    configured = os.environ.get("VION_LIBMPV")
    if configured or installed_runtime():
        return True
    if probe:
        print(json.dumps({"engine_error": "Windows libmpv runtime is missing"}), flush=True)
        return False
    consent = QMessageBox.question(
        None, APP_NAME,
        "윈도우용 libmpv가 필요합니다. 공식 mpv GitHub에서 검증된 재생 엔진을 다운로드할까요?\n"
        "Download the verified Windows playback engine from the official mpv release?",
    )
    if consent != QMessageBox.StandardButton.Yes:
        return False
    # Network and ZIP validation run outside the GUI thread.
    from threading import Thread
    from PySide6.QtCore import QObject, Signal
    class Result(QObject):
        done = Signal(object)

    result = Result()
    progress = QProgressDialog("Installing the verified mpv runtime…", "", 0, 0)
    progress.setCancelButton(None)
    progress.setWindowModality(Qt.WindowModality.ApplicationModal)
    error = []
    def complete(value):
        if value:
            error.append(value)
        progress.done(1)
    result.done.connect(complete, Qt.ConnectionType.QueuedConnection)
    def work():
        try:
            fetch_runtime()
        except Exception as failure:
            result.done.emit(failure)
        else:
            result.done.emit(None)
    Thread(target=work, daemon=True).start()
    progress.exec()
    if error or not installed_runtime():
        QMessageBox.critical(None, APP_NAME, "Could not install the verified Windows mpv runtime. Check the network and retry.")
        return False
    return True


def emit_probe(value, path=None):
    encoded = json.dumps(value, ensure_ascii=False)
    if path is not None:
        with path.open("a", encoding="utf-8") as f:
            f.write(encoded + "\n")
    elif sys.stdout is not None:
        print(encoded, flush=True)


def channels(path):
    from .library import load_source

    return [(row.name, row.url, row.headers) for row in load_source("local", str(path)) if row.url]


class Window(QMainWindow):
    def __init__(self, engine, items, args):
        super().__init__()
        self.setWindowTitle("VION")
        self.resize(860, 510)
        self.engine = engine
        self.items = items
        self.args = args
        self.index = -1
        self.state = None
        self.video = Video(engine)
        self.video.ready.connect(self.on_ready)
        self.video.failed.connect(self.fail)
        self.status = QLabel("Initializing libmpv")
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(self.video, 1)
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        buttons = [
            ("Previous", lambda: self.play((self.index - 1) % len(items))),
            ("Next", lambda: self.play((self.index + 1) % len(items))),
            ("Pause / Resume", lambda: engine.command("cycle", "pause")),
            ("Stop", lambda: engine.command("stop")),
            ("Fullscreen", self.fullscreen),
        ]
        for label, action in buttons:
            button = QPushButton(label)
            button.clicked.connect(action)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.setCentralWidget(root)
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self.inspect)
        self.timer.start()

    def on_ready(self):
        if self.items:
            QTimer.singleShot(0, lambda: self.play(0))

    def fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def play(self, index):
        self.index = index
        name, uri, *options = self.items[index]
        self.started = time.monotonic()
        self.cpu_started = time.process_time()
        self.state = {
            "channel": name, "media_opened": False, "video_output": False, "buffering": False,
        }
        self.playback_started = False
        self.video.last_frame_at = None
        self.status.setText(f"{name} · Connecting")
        if self.engine.hardware_only and sys.platform not in ("darwin", "win32"):
            message = "VideoToolbox decoding requires macOS"
            self.state["engine_error"] = message
            self.fail(message)
            return
        self.engine.load(uri, options[0] if options else {}, options[1] if len(options) > 1 else None)

    def fail(self, message):
        self.status.setText(message)
        if self.args.probe:
            emit_probe({"renderer_error": message}, self.args.probe_output)
            self.close()
            QApplication.exit(2)

    def inspect(self):
        events = dict(self.engine.events())
        if self.state is None:
            return
        elapsed = time.monotonic() - self.started
        prop = self.engine.property
        buffering = prop("paused-for-cache") == "yes"
        self.state["buffering"] |= buffering
        self.state["media_opened"] |= "file_loaded" in events
        self.playback_started |= "playback_restart" in events
        for diagnostic in ("software_fallback", "hardware_decode_error", "http_status", "network_error", "retry_after_seconds"):
            if diagnostic in events:
                self.state[diagnostic] = events[diagnostic]
        if "retry_after_seconds" in events:
            self.retry_after_until = time.monotonic() + events["retry_after_seconds"]
        if "error" in events:
            self.state["engine_error"] = events["error"]
        hardware = prop("hwdec-current") if self.playback_started else None
        if (self.engine.hardware_only and self.playback_started and prop("video-params/w")
                and hardware and not hardware.startswith(DECODER_FAMILY)):
            self.engine.command("stop")
            events["error"] = self.state["engine_error"] = ("D3D11VA decoding unavailable" if WINDOWS else "VideoToolbox decoding unavailable")
            self.playback_started = False
        if self.playback_started and prop("video-out-params/w") and self.video.isValid():
            self.state.update({
                label: prop(key) for label, key in {
                    "video_codec": "video-codec", "video_format": "video-format", "audio_codec": "audio-codec-name",
                    "width": "width", "height": "height", "fps": "container-fps",
                    "hwdec": "hwdec-current", "audio_device": "current-ao",
                    "av_sync_seconds": "avsync", "container": "file-format",
                    "audio_position": "audio-pts", "audio_output_format": "audio-out-params/format",
                    "playback_position": "time-pos", "pixel_format": "video-params/pixelformat",
                    "bit_depth": "video-params/plane-depth", "interlaced": "video-frame-info/interlaced",
                }.items()
            })
            if self.args.probe and not self.state["video_output"]:
                frame = self.video.grabFramebuffer()
                if not frame.isNull():
                    colors = {frame.pixel(x, y)
                              for x in range(frame.width() // 4, frame.width() * 3 // 4, max(1, frame.width() // 12))
                              for y in range(frame.height() // 4, frame.height() * 3 // 4, max(1, frame.height() // 12))}
                    if len(colors) > 1 or (colors and next(iter(colors)) & 0xFFFFFF):
                        self.state.update(video_output=True, startup_seconds=round(elapsed, 3))
        self.display_state(buffering)
        if self.args.probe and ("error" in events or elapsed >= self.args.timeout or (
            self.state["video_output"] and elapsed >= self.state["startup_seconds"] + self.args.hold
        )):
            self.state["observation_seconds"] = round(elapsed, 3)
            self.state["result"] = (
                "engine_error" if "error" in events else
                "video_output" if self.state["video_output"] else "deadline"
            )
            self.state.update(
                cpu_percent=round(100 * (time.process_time() - self.cpu_started) / elapsed, 1),
                process_peak_rss_bytes=peak_rss_bytes(),
                coreaudio_process_output_active=process_output_active(),
                audible_output="manual listening required",
            )
            emit_probe(self.state, self.args.probe_output)
            if self.index + 1 < len(self.items):
                self.play(self.index + 1)
            else:
                self.close()

    def display_state(self, buffering):
        name = self.state["channel"]
        detail = self.state.get("engine_error") or ("Buffering" if buffering else self.state.get("hwdec"))
        if detail:
            self.status.setText(f"{name} · {detail}")

    def closeEvent(self, event):
        self.timer.stop()
        self.video.release()
        self.engine.close()
        super().closeEvent(event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--playlist", type=Path)
    parser.add_argument("--decoder", choices=DECODERS)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--hold", type=float, default=0.75, help="seconds to observe after first visible output")
    parser.add_argument("--limit", type=int, help="limit the number of channels in this run")
    parser.add_argument("--probe-output", type=Path, help="Write probe results as JSON Lines")
    args = parser.parse_args()
    if args.probe_output is not None:
        if not args.probe:
            parser.error("--probe-output requires --probe")
        args.probe_output.write_text("", encoding="utf-8")
    if args.timeout <= 0 or args.hold < 0:
        parser.error("--timeout must be positive and --hold must be nonnegative")
    items = [(path.name, str(path.resolve(strict=True))) for path in args.files]
    if args.playlist:
        items += channels(args.playlist)
        items.sort(key=lambda item: item[0].casefold() not in {"ntv hd", "tbs news"})
    if args.limit is not None:
        if args.limit < 1:
            parser.error("--limit must be positive")
        items = items[:args.limit]
    if args.probe and not items:
        parser.error("--probe requires a local media file or --playlist")
    surface = QSurfaceFormat()
    surface.setVersion(3, 2)
    surface.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    QSurfaceFormat.setDefaultFormat(surface)
    if WINDOWS:
        from .windows_shell import register_shell_identity

        register_shell_identity()
    app = QApplication([sys.argv[0]])
    if WINDOWS:
        from PySide6.QtGui import QIcon
        from .appearance import BRAND_PATH

        app.setWindowIcon(QIcon(str(BRAND_PATH)))
    app.setOrganizationName("VION")
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    if WINDOWS and not ensure_windows_runtime(args.probe):
        return 1
    if args.probe:
        try:
            engine = Engine(args.decoder or AUTO_DECODER)
        except (OSError, RuntimeError) as error:
            emit_probe({"engine_error": str(error)}, args.probe_output)
            return 2
        engine.observe_decoder_log()
        window = Window(engine, items, args)
    else:
        from .desktop import Desktop

        from sqlite3 import Error as DatabaseError
        from .i18n import translate
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QMessageBox

        try:
            window = Desktop(items, args)
        except (DatabaseError, OSError, ValueError):
            language = QSettings().value("language", "en")
            QMessageBox.critical(None, APP_NAME, translate(
                language, "Could not safely open VION user data. Check available storage and file permissions."
            ))
            return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
