"""VION identity, background release checks and the About screen."""
from datetime import datetime
import json
from pathlib import Path
import platform
import httpx
import subprocess
import sys
import time

from PySide6.QtCore import QObject, QRunnable, QSize, QThreadPool, QStandardPaths, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QApplication, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from .appearance import BRAND_PATH
from .installer import prepare_install, running_bundle, start_replacement
from .releases import CHECK_INTERVAL, cached_release, download_release, fetch_release, version_key
from .version import APP_NAME, BUILD_NUMBER, RELEASES_URL, REPOSITORY_URL, VERSION

MESSAGES = {
    "no_stable": "No published stable release",
    "no_releases": "No published release",
    "rate_limited": "GitHub rate limit reached. Check again later.",
    "unavailable": "GitHub Releases are unavailable",
    "github_error": "GitHub could not complete the request",
    "network_error": "Network unavailable. The latest version could not be verified.",
    "invalid": "GitHub returned an unexpected release response",
}
DEFINITIVE = {"ok", "no_releases", "no_stable"}


class ReleaseSignals(QObject):
    finished = Signal(object)


class ReleaseJob(QRunnable):
    def __init__(self, previews, request):
        super().__init__()
        self.signals = ReleaseSignals()
        self.previews = previews
        self.request = request

    def run(self):
        self.signals.finished.emit(self.request(self.previews))

 
class DownloadJob(QRunnable):
    def __init__(self, release, destination):
        super().__init__()
        self.signals = ReleaseSignals()
        self.release = release
        self.destination = destination

    def run(self):
        try:
            result = download_release(self.release, self.destination)
        except (OSError, ValueError, KeyError, httpx.HTTPError):
            result = None
        self.signals.finished.emit(result)

 
class InstallJob(QRunnable):
    def __init__(self, release, path, app):
        super().__init__()
        self.signals = ReleaseSignals()
        self.release, self.path, self.app = release, path, app

    def run(self):
        try:
            result = prepare_install(self.release, self.path, self.app)
        except (OSError, ValueError, subprocess.SubprocessError):
            result = None
        self.signals.finished.emit(result)


class Updates(QObject):
    changed = Signal()
    available = Signal(object)

    def __init__(self, settings, parent, request=fetch_release):
        super().__init__(parent)
        self.settings = settings
        self.request = request
        self.previews = settings.value("updates/previews", not version_key(VERSION)[1], type=bool)
        self.automatic = settings.value("updates/automatic", True, type=bool)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.job = None
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.check)
        self._schedule()

    @staticmethod
    def prefix(previews):
        return "updates/preview" if previews else "updates/stable"

    def saved(self, previews=None):
        context = self.previews if previews is None else previews
        raw = self.settings.value(self.prefix(context), "{}")
        try:
            state = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        if not isinstance(state, dict):
            return {}
        for key in ("checked_at", "retry_at"):
            if not isinstance(state.get(key), (int, float)) or not 0 <= state[key] < 100_000_000_000:
                state.pop(key, None)
        return state

    @property
    def busy(self):
        return self.job is not None and self.job.previews == self.previews

    def _schedule(self):
        if not self.automatic:
            self.timer.stop()
            return
        saved = self.saved()
        now = time.time()
        checked = saved.get("checked_at", 0)
        due = max(checked + CHECK_INTERVAL if checked <= now else 0, saved.get("retry_at", 0))
        delay = min(CHECK_INTERVAL, max(1.2, due - now))
        self.timer.start(round(delay * 1000))

    def set_automatic(self, enabled):
        self.automatic = enabled
        self.settings.setValue("updates/automatic", enabled)
        self._schedule()
        if enabled:
            self.check()

    def set_previews(self, enabled):
        self.previews = enabled
        self.settings.setValue("updates/previews", enabled)
        self.changed.emit()
        self._schedule()
        self.check()

    def check(self, manual=False):
        if self.job is not None or (not manual and not self.automatic):
            return
        saved = self.saved()
        now = time.time()
        if now < saved.get("retry_at", 0):
            self._schedule()
            self.changed.emit()
            return
        age = now - saved.get("checked_at", 0)
        if not manual and 0 <= age < CHECK_INTERVAL:
            self._schedule()
            return
        job = ReleaseJob(self.previews, self.request)
        self.job = job
        job.signals.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        self.pool.start(job)
        self.changed.emit()

    def _finished(self, result):
        checked_channel = self.job.previews
        self.job = None
        state = self.saved(checked_channel)
        state.update(status=result.status, checked_at=time.time(), retry_at=result.retry_at)
        if result.status in DEFINITIVE:
            state["release"] = result.record()["release"]
        self.settings.setValue(self.prefix(checked_channel), json.dumps(state))
        self._schedule()
        self.changed.emit()
        if checked_channel != self.previews:
            self.check()
            return
        release = result.release
        if result.status == "ok" and release and release.comparison > 0:
            key = f"{self.prefix(checked_channel)}/notified"
            if self.settings.value(key) != release.tag:
                self.settings.setValue(key, release.tag)
                self.available.emit(release)


class AboutDialog(QDialog):
    def __init__(self, window, updates):
        super().__init__(window)
        self.window = window
        self.updates = updates
        t = window.t
        self.setWindowTitle(t("About VION"))
        self.resize(600, 550)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(19, 16, 19, 16)
        header = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(QIcon(str(BRAND_PATH)).pixmap(QSize(50, 50), self.devicePixelRatioF()))
        header.addWidget(mark)
        brand = QVBoxLayout()
        brand.addWidget(window.label(APP_NAME, "title"))
        brand.addWidget(window.label(t("Watch beyond."), "secondary"))
        header.addLayout(brand)
        header.addStretch()
        layout.addLayout(header)
        form = QFormLayout()
        for title, value in (
            ("Installed version", VERSION), ("Build number", BUILD_NUMBER),
            ("CPU architecture", platform.machine()), ("libmpv version", window.engine.property("mpv-version") or "—"),
            ("GitHub repository", REPOSITORY_URL),
        ):
            label = window.label(value)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(t(title), label)
        self.latest = window.label("—")
        self.last_checked = window.label("—")
        form.addRow(t("Latest version"), self.latest)
        form.addRow(t("Last checked"), self.last_checked)
        layout.addLayout(form)

        links = QHBoxLayout()
        links.addWidget(window.button("GitHub repository", lambda: open_link(REPOSITORY_URL)))
        links.addWidget(window.button("GitHub Releases", lambda: open_link(RELEASES_URL)))
        links.addWidget(window.button("Open-source licenses", self.licenses))
        links.addStretch()
        layout.addLayout(links)
        options = QHBoxLayout()
        automatic = QCheckBox(t("Check for updates automatically"), checked=updates.automatic)
        automatic.toggled.connect(updates.set_automatic)
        options.addWidget(automatic)
        previews = QCheckBox(t("Include Alpha and Beta releases"), checked=updates.previews)
        previews.toggled.connect(updates.set_previews)
        options.addWidget(previews)
        layout.addLayout(options)
        self.status = window.label(name="secondary")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(window.label(t("Release notes"), "eyebrow"))
        self.notes = QPlainTextEdit(readOnly=True)
        self.notes.setAccessibleName(t("Release notes"))
        layout.addWidget(self.notes, 1)
        actions = QHBoxLayout()
        self.check_button = window.button("Check for updates", lambda: updates.check(manual=True))
        actions.addWidget(self.check_button)
        self.download_job = None
        self.install_job = None
        self.downloaded = None
        self.downloaded_tag = None
        self.download_status = ""
        self.download = window.button("Open release", self.open_release)
        actions.addWidget(self.download)
        self.install_button = window.button("Install update", self.install_update)
        actions.addWidget(self.install_button)
        actions.addStretch()
        actions.addWidget(window.button("Close", self.hide))
        layout.addLayout(actions)
        updates.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        t = self.window.t
        state = self.updates.saved()
        release = cached_release(state)
        status = state.get("status")
        checked = state.get("checked_at")
        self.last_checked.setText(datetime.fromtimestamp(checked).strftime("%Y-%m-%d %H:%M") if checked else "—")
        suffix = t(" (cached)") if release and (self.updates.busy or status != "ok") else ""
        preview = t(" (prerelease)") if release and release.prerelease else ""
        self.latest.setText(release.version + preview + suffix if release else "—")
        if self.updates.busy:
            message = t("Checking GitHub Releases…")
        elif status == "ok" and release:
            if release.comparison > 0:
                message = t("Update available · {version}").format(version=release.version)
            elif release.comparison == 0:
                message = t("This version matches the latest release")
            else:
                message = t("This installation is newer than the latest release")
        else:
            message = t(MESSAGES.get(status, "No update check has run"))
        self.status.setText(t(self.download_status) if self.download_status else message)
        self.check_button.setEnabled(not self.updates.busy)
        self.notes.setPlainText(release.notes if release and release.notes else t("No release notes available"))
        checked_download = bool(release and status == "ok" and release.comparison > 0 and release.verified_download)
        self.download.setEnabled(bool(release and not self.download_job and not self.install_job))
        ready = bool(release and release.comparison > 0 and not release.prerelease
                     and self.downloaded_tag == release.tag and self.downloaded and self.downloaded.is_file())
        self.install_button.setVisible(ready)
        self.install_button.setEnabled(ready and not self.install_job)
        if release and self.downloaded_tag == release.tag and self.downloaded and self.downloaded.is_file():
            key = "Open downloaded DMG"
        elif checked_download:
            key = "Download ARM64 DMG"
        else:
            key = "Open release"
        self.download.setText(t(key))

    def open_release(self):
        state = self.updates.saved()
        release = cached_release(state)
        if not release or self.download_job:
            return
        if self.downloaded_tag == release.tag and self.downloaded and self.downloaded.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.downloaded)))
            return
        if state.get("status") != "ok" or release.comparison <= 0 or not release.verified_download:
            open_link(release.page)
            return
        directory = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))
        name = directory / f"{APP_NAME}-{release.version}-arm64.dmg"
        target, _ = QFileDialog.getSaveFileName(self, self.window.t("Download ARM64 DMG"), str(name), "DMG (*.dmg)")
        if not target:
            return
        self.download_status = "Downloading and verifying DMG…"
        job = DownloadJob(release, target)
        self.download_job = job
        job.signals.finished.connect(self.download_finished, Qt.ConnectionType.QueuedConnection)
        self.updates.pool.start(job)
        self.refresh()

    def download_finished(self, path):
        job, self.download_job = self.download_job, None
        if path:
            self.downloaded, self.downloaded_tag = path, job.release.tag
            self.download_status = "DMG verified. Choose Install update or open it manually."
        else:
            self.download_status = "Download failed or could not be verified. No update was installed."
        self.refresh()


    def install_update(self):
        release = cached_release(self.updates.saved())
        if (not release or release.tag != self.downloaded_tag or not self.downloaded
                or self.install_job or release.prerelease or release.comparison <= 0):
            return
        app = running_bundle()
        if app is None:
            self.download_status = "Could not replace this app. Open the verified DMG to install manually."
            self.refresh()
            return
        question = self.window.t("VION will quit and replace the app. The old app will be kept for recovery.")
        if QMessageBox.question(self, self.window.t("Install update"), question) != QMessageBox.StandardButton.Yes:
            return
        self.download_status = "Preparing the verified update…"
        job = InstallJob(release, self.downloaded, app)
        self.install_job = job
        job.signals.finished.connect(self.install_finished, Qt.ConnectionType.QueuedConnection)
        self.updates.pool.start(job)
        self.refresh()

    def install_finished(self, stage):
        job, self.install_job = self.install_job, None
        if stage:
            try:
                start_replacement(job.app, stage)
                QApplication.quit()
                return
            except (OSError, ValueError):
                pass
        self.download_status = "Could not replace this app. Open the verified DMG to install manually."
        self.refresh()

    def licenses(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.window.t("Open-source licenses"))
        dialog.resize(600, 380)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit(readOnly=True)
        root = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
        path = root / "THIRD_PARTY_NOTICES.md"
        try:
            text.setPlainText(path.read_text(encoding="utf-8"))
        except OSError:
            text.setPlainText(self.window.t("License notices are unavailable in this build"))
        layout.addWidget(text)
        layout.addWidget(self.window.button("Close", dialog.accept))
        dialog.exec()


def open_link(address):
    QDesktopServices.openUrl(QUrl(address))


class AboutMenu(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.screen = None
        self.notice = None
        self.notice_timer = QTimer(self, interval=12_000, singleShot=True)
        self.notice_timer.timeout.connect(self.hide_notice)
        self.updates = None if sys.platform == "win32" else Updates(window.settings, self)
        menu = window.menuBar().addMenu(window.t("About VION" if self.updates is None else "Updates"))
        about = QAction(window.t("About VION"), window)
        about.setMenuRole(QAction.MenuRole.AboutRole)
        about.triggered.connect(self.show)
        menu.addAction(about)
        if self.updates is None:
            release = QAction("GitHub Releases", window)
            release.triggered.connect(lambda: open_link(RELEASES_URL))
            menu.addAction(release)
            return
        check = QAction(window.t("Check for updates"), window)
        check.setMenuRole(QAction.MenuRole.NoRole)
        check.triggered.connect(self.check)
        menu.addAction(check)
        self.updates.available.connect(self.notify)

    def show(self):
        if self.updates is None:
            box = QMessageBox(self.window)
            box.setWindowTitle(APP_NAME)
            box.setText(f"{APP_NAME} {VERSION} · Windows x64")
            box.setInformativeText("Windows preview. Install new Windows builds from GitHub Releases.")
            box.exec()
            return
        if self.screen is None:
            self.screen = AboutDialog(self.window, self.updates)
        self.screen.show()
        self.screen.raise_()
        self.screen.activateWindow()

    def settings_entry(self, settings_dialog):
        settings_dialog.accept()
        self.show()

    def check(self):
        self.show()
        self.updates.check(manual=True)

    def notify(self, release):
        if self.window.isFullScreen():
            return
        if self.notice is None:
            self.notice = QPushButton()
            self.notice.clicked.connect(self.show)
            status = self.window.statusBar()
            status.setSizeGripEnabled(False)
            status.addWidget(self.notice)
        text = self.window.t("Update available · {version}").format(version=release.version)
        self.notice.setText(text)
        self.window.statusBar().show()
        self.notice_timer.start()

    def hide_notice(self):
        self.window.statusBar().hide()
