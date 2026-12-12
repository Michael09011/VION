"""Test real Qt settings widgets without using the user's profile or a native video engine."""
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from vion import desktop
from vion.library import Library


class FixtureEngine:
    def __init__(self, decoder):
        self.decoder = decoder
        self.hardware_only = False
        self.command_history = []

    def observe_decoder_log(self):
        pass

    def command(self, *args):
        self.command_history.append(args)

    def property(self, name):
        return None

    def events(self):
        return iter(())

    def switch_decoder(self, decoder):
        self.decoder = decoder

    def close(self):
        pass


def main():
    with TemporaryDirectory() as scratch:
        app = QApplication(sys.argv[:1])
        app.setOrganizationName("VIONRuntimeFixture")
        app.setApplicationName("VIONRuntimeFixture")
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, scratch)
        QSettings().setValue("updates/automatic", False)
        desktop.Engine = FixtureEngine
        window = desktop.Desktop([], Namespace(decoder=None, probe=False), Library(Path(scratch) / "fixture.sqlite"))
        video = window.video
        window.search.setText("fixture")
        window.playlist_page.edit()
        window.playlist_page.name.setText("Keep typed draft")
        assert window.setting("language", "ko")
        assert window.search.placeholderText() == "채널 검색"
        assert window.playlist_page.editor_title.text() == window.t("Add playlist")
        assert window.playlist_page.name.text() == "Keep typed draft"
        assert window.search.text() == "fixture"
        assert window.video is video
        assert window.setting("language", "ja")
        assert window.search.placeholderText() == window.t("Search channels")
        assert window.video is video
        assert window.setting("decoder", "no")
        assert window.engine.decoder == "no" and window.settings.value("decoder") == "no"
        window.playback_started = True
        window.state = {"hwdec": "no"}
        window.decoder_button.click()
        assert window.engine.decoder == "videotoolbox-copy"
        assert window.settings.value("decoder") == "no"
        calls = []
        window.start = lambda *args, **kwargs: calls.append((args, kwargs))
        window.target = ("fixture", "http://fixture.invalid/stream", None, True, None, {})
        window.state = {"engine_error": "loading failed", "http_status": 404}
        window.update_badges()
        assert window.decoder_button.text() == "AUTO"
        window.decoder_button.click()
        assert window.decoder_button.text() == "SW"
        assert not calls
        window.display_state(False)
        assert window.status.text().startswith("HTTP 404")
        window.state = {"engine_error": "decoder failed"}
        window.decoder_button.click()
        assert window.decoder_button.text() == "AUTO"
        assert len(calls) == 1 and calls[0][1]["retry"]
        window.rerun.start(1_000)
        assert window.setting("reconnect", "Off")
        assert not window.rerun.isActive()
        assert not any(c[0] == "loadfile" for c in window.engine.command_history)
        window.close()
        print("Qt language, draft field, decoder preference, quick switch and reconnect toggle passed")


if __name__ == "__main__":
    main()
