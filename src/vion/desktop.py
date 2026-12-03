"""VION desktop workspace built around the verified native player."""
from pathlib import Path
from datetime import datetime
import time

from PySide6.QtCore import QEvent, QObject, QRunnable, QSettings, QStandardPaths, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
    QProgressBar, QSlider, QSplitter, QVBoxLayout, QWidget,
)

from .app import Window
from .epg import Guide
from .icons import icon
from .i18n import translate
from .library import Library, load_source
from .logos import Logos
from .mpv import Engine

THEME = """
QMainWindow, QDialog, QWidget#workspace { background: @base; color: @text; }
QWidget { color: @text; font-size: 13px; }
QFrame#navigation, QFrame#browser { background: @panel; border-radius: 10px; }
QLabel#brand { font-size: 23px; font-weight: 700; color: @accent; }
QLabel#title { font-size: 19px; font-weight: 600; }
QLabel#status { color: @muted; padding: 3px 0; }
QPushButton, QComboBox, QLineEdit { background: @control; border: 0; border-radius: 6px; padding: 7px 10px; }
QPushButton:hover, QComboBox:hover { background: @hover; }
QPushButton:checked, QListWidget::item:selected { background: @selection; color: @text; }
QPushButton:focus, QLineEdit:focus { border: 1px solid @accent; }
QListWidget { border: 0; background: transparent; outline: 0; }
QListWidget::item { padding: 9px 8px; border-radius: 5px; }
QListWidget::item:hover { background: @hover; }
QComboBox QAbstractItemView { background: @panel; selection-background-color: @selection; }
"""
PALETTES = {
    "Dark": ("#101216", "#191c22", "#f0f4fc", "#9dacbf", "#8cbaff", "#242a34", "#303947", "#23446c"),
    "Light": ("#edf1f7", "#ffffff", "#15243a", "#475c77", "#245caa", "#e4ebf5", "#d4e0f0", "#bad6fc"),
}


class Result(QObject):
    complete = Signal(object, object)


class SourceTask(QRunnable):
    def __init__(self, library, name, kind, location, source_id):
        super().__init__()
        self.result = Result()
        self.library = library
        self.fields = name, kind, location, source_id

    def run(self):
        name, kind, location, source_id = self.fields
        try:
            channels = load_source(kind, location, name)
            identifier = self.library.save(name, kind, location, channels, source_id)
            self.result.complete.emit(identifier, None)
        except (OSError, ValueError):
            self.result.complete.emit(None, "The source could not be read or contained no supported channels.")
        except Exception as error:
            self.result.complete.emit(None, f"Source update failed ({type(error).__name__}).")


def panel(name):
    frame = QFrame()
    frame.setObjectName(name)
    return frame, QVBoxLayout(frame)


class Desktop(Window):
    def __init__(self, items, args, library=None):
        self.settings = QSettings()
        self.language = self.settings.value("language", "en")
        decoder = args.decoder or self.settings.value("decoder", "videotoolbox-copy")
        if decoder not in {"videotoolbox-copy", "videotoolbox", "no"}:
            decoder = "videotoolbox-copy"
        self.decoder = decoder
        self.initial_items = items
        self.library = library or Library(
            Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
            / "library.sqlite3"
        )
        self.guide = Guide(self.library)
        self.current = None
        self.entries = []
        self.mode = "Home"
        self.tasks = {}
        self.recorded = False
        self.retries = 0
        self.rerun = QTimer()
        self.rerun.setSingleShot(True)
        self.rerun.timeout.connect(self.reconnect)
        super().__init__(Engine(decoder), items, args)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.logos = Logos(
            Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)) / "logos",
            self.pool, self,
        )
        self.logos.available.connect(self.logo_loaded)
        self.setMinimumSize(560, 340)
        self.resize(1160, 680)
        if geometry := self.settings.value("geometry"):
            self.restoreGeometry(geometry)
        old = self.takeCentralWidget()
        self.video.setParent(None)
        self.status.setParent(None)
        old.deleteLater()

        shell = QWidget()
        shell.setObjectName("workspace")
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(12, 12, 12, 12)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self.split)
        self.navigation, nav = panel("navigation")
        brand = QLabel("VION")
        brand.setObjectName("brand")
        nav.addWidget(brand)
        self.sections = {}
        self.icon_buttons = {}
        for section, glyph in zip(("Home", "Channels", "Favorites", "Recent"), ("home", "channels", "favorite", "recent")):
            button = QPushButton(self.t(section), checkable=True)
            button.clicked.connect(lambda checked, value=section: self.select(value))
            nav.addWidget(button)
            self.sections[section] = button
            self.icon_buttons[button] = glyph
        for label, action, glyph in (
            ("Programme guide", self.open_guide, "guide"), ("IPTV sources", self.sources, "sources"),
        ):
            button = self.button(label, action)
            self.icon_buttons[button] = glyph
            nav.addWidget(button)
        nav.addStretch()
        nav.addWidget(self.button("Settings", self.preferences))
        nav.addWidget(self.button("Diagnostics", self.diagnostics))
        self.split.addWidget(self.navigation)

        center = QWidget()
        body = QVBoxLayout(center)
        body.setContentsMargins(8, 0, 8, 0)
        self.title = QLabel("Watch beyond.")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setObjectName("title")
        body.addWidget(self.title)
        body.addWidget(self.video, 1)
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        body.addWidget(self.status)
        self.programme = QLabel()
        self.programme.setTextFormat(Qt.TextFormat.PlainText)
        body.addWidget(self.programme)
        self.programme_progress = QProgressBar(maximum=100, textVisible=False)
        self.programme_progress.setFixedHeight(3)
        body.addWidget(self.programme_progress)
        self.programme_progress.hide()
        self.controls = QWidget()
        controls = QHBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        for label, action, glyph in [
            ("Previous channel", lambda: self.step(-1), "previous"),
            ("Play / Pause", self.pause, "pause"), ("Stop", self.stop, "stop"),
            ("Next channel", lambda: self.step(1), "next"),
            ("Mute", lambda: self.engine.command("cycle", "mute"), "volume"),
        ]:
            button = self.button("", action)
            button.setToolTip(self.t(label))
            button.setAccessibleName(self.t(label))
            self.icon_buttons[button] = glyph
            controls.addWidget(button)
        volume = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100)
        volume.setAccessibleName(self.t("Volume"))
        volume.setMaximumWidth(106)
        volume.setValue(self.settings.value("volume", 80, type=int))
        volume.valueChanged.connect(self.volume)
        controls.addWidget(volume)
        controls.addStretch()
        playback_menu = QPushButton(self.t("Playback"))
        playback_menu.setMenu(self.playback_menu(playback_menu))
        controls.addWidget(playback_menu)
        full = self.button("", self.fullscreen)
        full.setToolTip(self.t("Full screen"))
        full.setAccessibleName(self.t("Full screen"))
        self.icon_buttons[full] = "full"
        controls.addWidget(full)
        body.addWidget(self.controls)
        self.split.addWidget(center)

        self.browser, listing = panel("browser")
        toolbar = QHBoxLayout()
        self.search = QLineEdit(placeholderText=self.t("Search channels"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        toolbar.addWidget(self.search)
        self.star = self.button("★", self.favorite)
        self.star.setAccessibleName("Toggle favorite for selected channel")
        toolbar.addWidget(self.star)
        listing.addLayout(toolbar)
        self.category, self.country = QComboBox(), QComboBox()
        for combo in (self.category, self.country):
            combo.currentIndexChanged.connect(self.filter)
            listing.addWidget(combo)
        self.list = QListWidget()
        self.list.verticalScrollBar().valueChanged.connect(lambda _: self.request_logos())
        self.list.itemActivated.connect(lambda item: self.activate(item.data(Qt.ItemDataRole.UserRole)))
        listing.addWidget(self.list, 1)
        self.count = QLabel()
        listing.addWidget(self.count)
        self.split.addWidget(self.browser)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([155, 690, 280])
        self.setCentralWidget(shell)
        for sequence, action in [
            ("Space", self.pause), ("F", self.fullscreen), ("Esc", self.leave_fullscreen),
            ("Meta+1", lambda: self.navigation.setVisible(self.navigation.isHidden())),
            ("Meta+2", lambda: self.browser.setVisible(self.browser.isHidden())),
        ]:
            shortcut = QShortcut(QKeySequence(sequence), self.video)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(action)
        self.fullscreen_timer = QTimer(self, interval=2400, singleShot=True)
        self.fullscreen_timer.timeout.connect(self.hide_controls)
        self.video.setMouseTracking(True)
        self.video.installEventFilter(self)
        self.video.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.volume(volume.value())
        self.select("Home")
        self.apply_theme()
        self.guide_clock = QTimer(self, interval=60_000)
        self.guide_clock.timeout.connect(self.update_programme)
        self.guide_clock.start()
        self.refresh_clock = QTimer(self, interval=3_600_000)
        self.refresh_clock.timeout.connect(self.refresh_due_guides)
        self.refresh_clock.start()
        QTimer.singleShot(1500, self.refresh_due_guides)

    def open_guide(self):
        from .guide_ui import open_guide

        open_guide(self)
        self.update_programme()

    def update_programme(self):
        self.programme_progress.hide()
        if self.isFullScreen():
            return
        entry = next((entry for entry in self.entries if entry.id == self.current), None)
        if entry is None:
            self.programme.clear()
            return
        source, station, _ = self.guide.resolve(entry)
        now = int(time.time())
        rows = self.guide.schedule(source, station, now, now + 86_400) if station else []
        current = next((row for row in rows if row.start <= now < row.stop), None)
        following = next((row for row in rows if row.start > now), None)
        labels = []
        if current:
            labels.append(f"{self.t('Now')}  {current.title}")
            self.programme_progress.setValue(int(100 * (now - current.start) / (current.stop - current.start)))
            self.programme_progress.show()
        if following:
            clock = datetime.fromtimestamp(following.start).strftime("%H:%M")
            labels.append(f"{self.t('Next')}  {clock}  {following.title}")
        self.programme.setText("    ·    ".join(labels) or self.t("No programme information"))

    def refresh_due_guides(self):
        from .guide_ui import GuideTask

        if self.tasks or not self.settings.value("auto_epg", False, type=bool):
            return
        deadline = time.time() - 43_200
        for identifier, name, location, remote, priority, updated in self.guide.sources():
            if updated >= deadline:
                continue
            task = GuideTask(self.guide, (name, location, remote, priority, identifier))
            key = id(task)
            self.tasks[key] = task
            task.result.complete.connect(
                lambda _, error, token=key: self.guide_refresh_finished(token, error),
                Qt.ConnectionType.QueuedConnection,
            )
            self.pool.start(task)

    def guide_refresh_finished(self, token, error):
        self.tasks.pop(token, None)
        if not error:
            self.update_programme()

    def t(self, text):
        return translate(self.language, text)

    def button(self, label, action):
        button = QPushButton(self.t(label))
        button.clicked.connect(action)
        return button

    def apply_theme(self):
        theme = self.settings.value("theme", "Dark")
        if theme == "System":
            theme = "Dark" if self.palette().window().color().lightness() < 128 else "Light"
        style = THEME
        for token, color in zip(
            ("base", "panel", "text", "muted", "accent", "control", "hover", "selection"),
            PALETTES.get(theme, PALETTES["Dark"]),
        ):
            style = style.replace("@" + token, color)
        self.setStyleSheet(style)
        colors = PALETTES.get(theme, PALETTES["Dark"])
        for button, glyph in self.icon_buttons.items():
            button.setIcon(icon(glyph, colors[2]))

    def on_ready(self):
        if self.initial_items:
            QTimer.singleShot(0, lambda: self.start(*self.initial_items[0]))
        else:
            last = self.settings.value("last_channel", type=int)
            if last:
                for index in range(self.list.count()):
                    item = self.list.item(index)
                    if item.data(Qt.ItemDataRole.UserRole) == last:
                        self.list.setCurrentItem(item)
                        break
            self.status.setText(self.t("Choose a channel or add an IPTV source."))

    def select(self, mode):
        self.mode = mode
        for name, button in self.sections.items():
            button.setChecked(name == mode)
        self.reload()

    def reload(self):
        self.entries = self.library.entries()
        for combo, label, field in (
            (self.category, "All categories", "category"), (self.country, "All countries", "country")
        ):
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(self.t(label), "")
            for value in sorted({getattr(entry.channel, field) for entry in self.entries} - {""}):
                combo.addItem(value, value)
            combo.setCurrentIndex(max(0, combo.findData(current)))
            combo.blockSignals(False)
        self.filter()

    def filter(self):
        query = self.search.text().strip().casefold()
        category, country = self.category.currentData(), self.country.currentData()
        rows = [
            row for row in self.entries if
            (not category or row.channel.category == category)
            and (not country or row.channel.country == country)
            and (not query or query in f"{row.channel.name} {row.channel.category}".casefold())
            and (self.mode != "Favorites" or row.favorite)
            and (self.mode != "Recent" or row.watched is not None)
        ]
        if self.mode == "Recent":
            rows.sort(key=lambda row: row.watched, reverse=True)
        elif self.mode == "Home":
            rows.sort(key=lambda row: (not row.channel.featured, row.channel.name.casefold()))
        else:
            rows.sort(key=lambda row: row.channel.name.casefold())
        current = self.list.currentItem()
        selected = current.data(Qt.ItemDataRole.UserRole) if current else self.current
        self.list.clear()
        duplicates = set()
        for row in rows:
            channel = row.channel
            key = channel.name.casefold(), channel.url
            if key in duplicates and row.id != selected:
                continue
            duplicates.add(key)
            item = QListWidgetItem(("★  " if row.favorite else "") + channel.name, self.list)
            item.setData(Qt.ItemDataRole.UserRole, row.id)
            item.setToolTip(channel.category)
            item.setData(Qt.ItemDataRole.UserRole + 1, channel.logo)
            item.setIcon(self.logos.icon(channel.logo))
            if row.id == selected:
                self.list.setCurrentItem(item)
        self.count.setText(self.t("{count} channels").format(count=self.list.count()))
        QTimer.singleShot(0, self.request_logos)

    def request_logos(self):
        if not self.settings.value("logos", False, type=bool) or not self.browser.isVisible():
            return
        start = max(0, self.list.indexAt(self.list.viewport().rect().topLeft()).row())
        for index in range(start, min(self.list.count(), start + 10)):
            self.logos.request(self.list.item(index).data(Qt.ItemDataRole.UserRole + 1))

    def logo_loaded(self, url, icon):
        for index in range(self.list.count()):
            item = self.list.item(index)
            if item.data(Qt.ItemDataRole.UserRole + 1) == url:
                item.setIcon(icon)
        self.request_logos()

    def favorite(self):
        if item := self.list.currentItem():
            self.library.toggle_favorite(item.data(Qt.ItemDataRole.UserRole))
            self.reload()

    def activate(self, identifier):
        entry = next((entry for entry in self.entries if entry.id == identifier), None)
        if entry:
            self.start(entry.channel.name, entry.channel.url, entry.id, live=entry.channel.live)

    def start(self, name, url, identifier=None, *, live=False, retry=False):
        if not self.video.renderer:
            self.status.setText("Video renderer unavailable")
            return
        self.rerun.stop()
        if not retry:
            self.retries = 0
        self.current, self.recorded = identifier, False
        self.target = name, url, identifier, live
        self.title.setText(name)
        self.update_programme()
        self.items = [(name, url)]
        self.play(0)
        self.video.setFocus()

    def step(self, direction):
        count = self.list.count()
        if count:
            cursor = self.list.currentRow()
            index = (cursor + direction) % count if cursor >= 0 else (0 if direction > 0 else count - 1)
            self.list.setCurrentRow(index)
            self.activate(self.list.item(index).data(Qt.ItemDataRole.UserRole))

    def pause(self):
        if self.state:
            self.engine.command("cycle", "pause")

    def stop(self):
        self.rerun.stop()
        self.state = None
        self.engine.command("stop")
        self.status.setText(self.t("Stopped"))

    def volume(self, value):
        self.engine.command("set", "volume", str(value))
        self.settings.setValue("volume", value)

    def fullscreen(self):
        if self.isFullScreen():
            self.fullscreen_timer.stop()
            self.showNormal()
            self.navigation.setVisible(self.old_panels[0])
            self.browser.setVisible(self.old_panels[1])
            self.controls.show()
            self.title.show()
            self.status.show()
            self.programme.show()
            self.update_programme()
        else:
            self.old_panels = self.navigation.isVisible(), self.browser.isVisible()
            for widget in (self.navigation, self.browser, self.controls, self.title, self.status, self.programme, self.programme_progress):
                widget.hide()
            self.showFullScreen()
        self.video.setFocus()

    def eventFilter(self, watched, event):
        if watched is self.video and self.isFullScreen() and event.type() == QEvent.Type.MouseMove:
            self.controls.show()
            self.fullscreen_timer.start()
        return super().eventFilter(watched, event)

    def playback_menu(self, parent):
        menu = QMenu(parent)
        aspect = menu.addMenu(self.t("Aspect ratio"))
        for label, value in (("Original", "no"), ("16:9", "16:9"), ("4:3", "4:3")):
            aspect.addAction(self.t(label), lambda mode=value: self.engine.command("set", "video-aspect-override", mode))
        for label, kind, key in (("Audio track", "audio", "aid"), ("Subtitle track", "sub", "sid")):
            tracks = menu.addMenu(self.t(label))
            tracks.aboutToShow.connect(lambda sub=tracks, media=kind, option=key: self.fill_tracks(sub, media, option))
        menu.addAction(self.t("Toggle always on top"), self.toggle_top)
        menu.addAction(self.t("Mini player"), self.mini_player)
        return menu

    def fill_tracks(self, menu, kind, option):
        menu.clear()
        menu.addAction(self.t("Automatic"), lambda: self.engine.command("set", option, "auto"))
        menu.addAction(self.t("Off"), lambda: self.engine.command("set", option, "no"))
        count = int(self.engine.property("track-list/count") or 0)
        for index in range(count):
            prefix = f"track-list/{index}/"
            if self.engine.property(prefix + "type") != kind:
                continue
            identifier = self.engine.property(prefix + "id")
            label = self.engine.property(prefix + "title") or self.engine.property(prefix + "lang") or identifier
            if identifier:
                menu.addAction(label, lambda value=identifier: self.engine.command("set", option, value))

    def mini_player(self):
        if getattr(self, "mini_state", None):
            geometry, nav, browser = self.mini_state
            self.mini_state = None
            self.setMinimumSize(560, 340)
            self.restoreGeometry(geometry)
            self.navigation.setVisible(nav)
            self.browser.setVisible(browser)
        elif not self.isFullScreen():
            self.mini_state = self.saveGeometry(), self.navigation.isVisible(), self.browser.isVisible()
            self.navigation.hide()
            self.browser.hide()
            self.setMinimumSize(390, 240)
            self.resize(435, 295)

    def toggle_top(self):
        geometry = self.saveGeometry()
        flag = Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlag(flag, not bool(self.windowFlags() & flag))
        self.show()
        self.restoreGeometry(geometry)

    def hide_controls(self):
        if self.controls.underMouse():
            self.fullscreen_timer.start()
        else:
            self.controls.hide()

    def leave_fullscreen(self):
        if self.isFullScreen():
            self.fullscreen()

    def inspect(self):
        super().inspect()
        if self.state is None:
            return
        if self.playback_started and not self.recorded:
            self.recorded = True
            self.state["startup_seconds"] = round(time.monotonic() - self.started, 3)
            if self.current is not None:
                self.settings.setValue("last_channel", self.current)
                self.library.watched(self.current)
                self.reload()
        if (
            self.state.get("engine_error") and self.target[3]
            and self.settings.value("reconnect", True, type=bool)
            and self.retries < 3 and not self.rerun.isActive()
        ):
            self.rerun.start(1000 * 2 ** self.retries)

    def reconnect(self):
        if self.state:
            self.retries += 1
            name, url, identifier, live = self.target
            self.start(name, url, identifier, live=live, retry=True)

    def sources(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.t("IPTV sources"))
        dialog.resize(500, 300)
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        layout.addWidget(listing)
        status = QLabel()
        layout.addWidget(status)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)

        def refresh_list():
            listing.clear()
            for source in self.library.sources():
                item = QListWidgetItem(source[1], listing)
                item.setData(Qt.ItemDataRole.UserRole, source)

        def submit(name, kind, location, identifier=None):
            status.setText("Updating source…")
            dialog.setEnabled(False)
            task = SourceTask(self.library, name, kind, location, identifier)
            key = id(task)
            self.tasks[key] = task

            def finished(_, error):
                self.tasks.pop(key, None)
                dialog.setEnabled(True)
                status.setText(error or "Source updated")
                refresh_list()
                self.reload()

            task.result.complete.connect(finished, Qt.ConnectionType.QueuedConnection)
            self.pool.start(task)

        def current():
            item = listing.currentItem()
            return item.data(Qt.ItemDataRole.UserRole) if item else None

        def edit(kind=None):
            old = current() if kind is None else None
            if kind is None and old is None:
                return
            identifier, name, kind, location = old or (None, "", kind, "")
            if kind == "local":
                location, _ = QFileDialog.getOpenFileName(dialog, "Import IPTV playlist", location, "Playlists (*.json *.m3u *.m3u8)")
                if not location:
                    return
                name = name or Path(location).stem
            else:
                location, ok = QInputDialog.getText(dialog, "Source address", "HTTP or HTTPS URL", text=location)
                if not ok or not location.strip():
                    return
            name, ok = QInputDialog.getText(dialog, "Source name", "Name", text=name)
            if ok and name.strip():
                submit(name.strip(), kind, location.strip(), identifier)

        def refresh():
            if row := current():
                submit(row[1], row[2], row[3], row[0])

        def remove():
            if (row := current()) and QMessageBox.question(
                dialog, "Remove source", "Remove this source and its channels?"
            ) == QMessageBox.StandardButton.Yes:
                self.library.remove(row[0])
                refresh_list()
                self.reload()

        for text, action in (
            ("Import file", lambda: edit("local")), ("Add URL", lambda: edit("remote")),
            ("Add stream", lambda: edit("direct")), ("Edit", edit), ("Refresh", refresh), ("Remove", remove),
        ):
            buttons.addWidget(self.button(text, action))
        refresh_list()
        dialog.exec()

    def preferences(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.t("Settings"))
        form = QFormLayout(dialog)
        for label, key, options, current in (
            ("Language (next launch)", "language", ["en", "ko", "ja"], self.language),
            ("Appearance", "theme", ["Dark", "Light", "System"], self.settings.value("theme", "Dark")),
            ("Decoder (next launch)", "decoder", ["videotoolbox-copy", "videotoolbox", "no"], self.decoder),
            ("Auto-refresh EPG", "auto_epg", ["On", "Off"], "On" if self.settings.value("auto_epg", False, type=bool) else "Off"),
            ("Download channel logos", "logos", ["On", "Off"], "On" if self.settings.value("logos", False, type=bool) else "Off"),
            ("Reconnect", "reconnect", ["On", "Off"], "On" if self.settings.value("reconnect", True, type=bool) else "Off"),
        ):
            combo = QComboBox()
            language_labels = {"en": "English", "ko": "한국어", "ja": "日本語"}
            for value in options:
                combo.addItem(language_labels.get(value, self.t(value)), value)
            combo.setCurrentIndex(max(0, combo.findData(current)))
            combo.currentIndexChanged.connect(lambda index, name=key, widget=combo: self.setting(name, widget.itemData(index)))
            form.addRow(self.t(label), combo)
        dialog.exec()

    def setting(self, key, value):
        self.settings.setValue(key, value == "On" if key in {"reconnect", "auto_epg", "logos"} else value)
        if key == "logos":
            self.request_logos()
        if key == "theme":
            self.apply_theme()

    def diagnostics(self):
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Playback diagnostics")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        lines = [f"Engine: {self.engine.property('mpv-version') or 'libmpv'}", f"Reconnect attempts: {self.retries}"]
        if self.state:
            lines.extend(f"{key}: {value}" for key, value in self.state.items() if value is not None)
            for key in ("video-bitrate", "audio-bitrate", "cache-buffering-state", "decoder-frame-drop-count"):
                if value := self.engine.property(key):
                    lines.append(f"{key}: {value}")
        dialog.setText("\n".join(lines))
        dialog.exec()

    def closeEvent(self, event):
        self.rerun.stop()
        if not self.isFullScreen():
            self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(event)
