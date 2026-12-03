"""VION desktop workspace built around the verified native player."""
from pathlib import Path
from datetime import datetime
import time

from PySide6.QtCore import QEvent, QLibraryInfo, QObject, QRunnable, QSettings, QSize, QStandardPaths, QThreadPool, QTimer, QTranslator, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
    QProgressBar, QSizePolicy, QSlider, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from .app import Window
from .appearance import BRAND_PATH, FAVORITE_ROLE, PROGRAMME_ROLE, ChannelDelegate, apply_palette
from .epg import Guide
from .icons import icon
from .i18n import translate
from .library import Library, is_web_url, load_source
from .logos import Logos
from .mpv import Engine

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
            self.result.complete.emit(None, ("Source update failed", type(error).__name__))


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

        self.qt_translator = QTranslator(self)
        if self.language in {"ko", "ja"} and self.qt_translator.load(
            f"qtbase_{self.language}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        ):
            QApplication.instance().installTranslator(self.qt_translator)
        self.build_workspace()
        self.volume(self.volume_slider.value())
        self.select("Home")
        self.refresh_programme_labels()
        self.apply_theme()
        self.guide_clock = QTimer(self, interval=60_000)
        self.guide_clock.timeout.connect(self.refresh_programme_labels)
        self.guide_clock.start()
        self.refresh_clock = QTimer(self, interval=3_600_000)
        self.refresh_clock.timeout.connect(self.refresh_due_guides)
        self.refresh_clock.start()
        QTimer.singleShot(1500, self.refresh_due_guides)

    def build_workspace(self):
        shell = QWidget()
        shell.setObjectName("workspace")
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setHandleWidth(5)
        self.split.setChildrenCollapsible(False)
        layout.addWidget(self.split)
        self.sections = {}
        self.icon_buttons = {}
        self.rail_buttons = {}
        self.rail_compact = self.settings.value("rail_compact", False, type=bool)
        self.programmes = {}
        self.split.addWidget(self.build_rail())
        self.split.addWidget(self.build_player())
        self.split.addWidget(self.build_browser())
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([170, 730, self.settings.value("channel_width", 277, type=int)])
        self.setCentralWidget(shell)
        self.browser.setVisible(self.settings.value("channel_panel", True, type=bool))
        self.sync_rail()
        for sequence, action, context in [
            ("Space", self.pause, Qt.ShortcutContext.WidgetShortcut),
            ("F", self.fullscreen, Qt.ShortcutContext.WidgetShortcut),
            ("Esc", self.leave_fullscreen, Qt.ShortcutContext.WindowShortcut),
            ("Meta+1", self.toggle_rail, Qt.ShortcutContext.WindowShortcut),
            ("Meta+2", self.toggle_browser, Qt.ShortcutContext.WindowShortcut),
        ]:
            shortcut = QShortcut(QKeySequence(sequence), self.video if context == Qt.ShortcutContext.WidgetShortcut else self)
            shortcut.setContext(context)
            shortcut.activated.connect(action)
        self.fullscreen_timer = QTimer(self, interval=2400, singleShot=True)
        self.fullscreen_timer.timeout.connect(self.hide_controls)
        self.video.setMouseTracking(True)
        self.video.installEventFilter(self)
        self.video.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def label(self, text="", name=""):
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setObjectName(name)
        return label

    def action(self, label, glyph, handler, *, kind="quiet", text=True):
        button = self.button(label if text else "", handler)
        button.setObjectName(kind)
        button.setAccessibleName(self.t(label))
        button.setToolTip(self.t(label))
        button.setIconSize(QSize(18, 18))
        self.icon_buttons[button] = glyph
        return button

    def build_rail(self):
        self.navigation, nav = panel("navigation")
        nav.setContentsMargins(10, 16, 10, 12)
        nav.setSpacing(3)
        brand_row = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(QIcon(str(BRAND_PATH)).pixmap(QSize(30, 30), self.devicePixelRatioF()))
        brand_row.addWidget(mark)
        self.wordmark = self.label("VION", "brand")
        brand_row.addWidget(self.wordmark, 1)
        nav.addLayout(brand_row)
        nav.addSpacing(14)
        for section, glyph in (
            ("Home", "home"), ("Channels", "channels"), ("Favorites", "favorite"), ("Recent", "recent"),
        ):
            button = self.action(section, glyph, lambda value=section: self.select(value), kind="rail")
            button.setCheckable(True)
            nav.addWidget(button)
            self.sections[section] = button
            self.rail_buttons[button] = section
        nav.addSpacing(9)
        for label, glyph, callback in (
            ("Programme guide", "guide", self.open_guide), ("IPTV sources", "sources", self.sources),
        ):
            button = self.action(label, glyph, callback, kind="rail")
            self.rail_buttons[button] = label
            nav.addWidget(button)
        nav.addStretch()
        for label, glyph, callback in (
            ("Diagnostics", "diagnostics", self.diagnostics), ("Settings", "settings", self.preferences),
        ):
            button = self.action(label, glyph, callback, kind="rail")
            self.rail_buttons[button] = label
            nav.addWidget(button)
        return self.navigation

    def build_player(self):
        center = QWidget()
        body = QVBoxLayout(center)
        body.setContentsMargins(14, 12, 14, 12)
        body.setSpacing(8)
        self.player_header = QWidget()
        header = QHBoxLayout(self.player_header)
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self.action("Toggle sidebar", "sidebar", self.toggle_rail, text=False))
        self.title = self.label(self.t("Home"), "title")
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        header.addWidget(self.title, 1)
        self.badges = [self.label(name="liveBadge"), self.label(name="badge"), self.label(name="badge")]
        for badge in self.badges:
            badge.hide()
            header.addWidget(badge)
        header.addWidget(self.action("Toggle channel panel", "panel", self.toggle_browser, text=False))
        body.addWidget(self.player_header)

        self.video_stack = QStackedWidget()
        self.video.setMinimumSize(1, 1)
        self.video_stack.addWidget(self.video)
        self.empty_video = QWidget()
        self.empty_video.setObjectName("emptyVideo")
        empty = QVBoxLayout(self.empty_video)
        empty.setContentsMargins(12, 12, 12, 12)
        empty.addStretch()
        mark = QLabel()
        mark.setPixmap(QIcon(str(BRAND_PATH)).pixmap(QSize(62, 62), self.devicePixelRatioF()))
        empty.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        empty.addWidget(self.label("Watch beyond.", "panelTitle"), 0, Qt.AlignmentFlag.AlignHCenter)
        message = self.label(self.t("Choose a channel or add an IPTV source."), "secondary")
        message.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        message.setWordWrap(True)
        empty.addWidget(message, 0, Qt.AlignmentFlag.AlignHCenter)
        empty.addWidget(self.button("IPTV sources", self.sources), 0, Qt.AlignmentFlag.AlignHCenter)
        empty.addStretch()
        self.video_stack.addWidget(self.empty_video)
        body.addWidget(self.video_stack, 1)

        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        body.addWidget(self.status)
        self.controls = QWidget()
        controls = QHBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)
        for label, handler, glyph in (
            ("Previous channel", lambda: self.step(-1), "previous"),
            ("Play / Pause", self.pause, "pause"),
            ("Stop", self.stop, "stop"),
            ("Next channel", lambda: self.step(1), "next"),
            ("Mute", lambda: self.engine.command("cycle", "mute"), "volume"),
        ):
            button = self.action(label, glyph, handler, kind="primary" if glyph == "pause" else "transport", text=False)
            controls.addWidget(button)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100)
        self.volume_slider.setAccessibleName(self.t("Volume"))
        self.volume_slider.setFixedWidth(73)
        self.volume_slider.setValue(self.settings.value("volume", 80, type=int))
        self.volume_slider.valueChanged.connect(self.volume)
        controls.addWidget(self.volume_slider)
        controls.addStretch()
        playback_menu = QPushButton(self.t("Playback"))
        playback_menu.setObjectName("quiet")
        playback_menu.setMenu(self.playback_menu(playback_menu))
        controls.addWidget(playback_menu)
        controls.addWidget(self.action("Full screen", "full", self.fullscreen, kind="transport", text=False))
        body.addWidget(self.controls)

        self.programme_card, card = panel("programmeCard")
        card.setContentsMargins(11, 7, 11, 7)
        card.setSpacing(4)
        captions = QHBoxLayout()
        self.programme = self.label()
        self.programme.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.next_programme = self.label(name="secondary")
        self.next_programme.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        captions.addWidget(self.programme, 3)
        captions.addWidget(self.next_programme, 2)
        card.addLayout(captions)
        self.programme_progress = QProgressBar(maximum=100, textVisible=False)
        self.programme_progress.setFixedHeight(3)
        card.addWidget(self.programme_progress)
        self.programme_progress.hide()
        self.programme_card.hide()
        body.addWidget(self.programme_card)
        return center

    def build_browser(self):
        self.browser, listing = panel("browser")
        self.browser.setMinimumWidth(190)
        listing.setContentsMargins(12, 13, 12, 10)
        listing.setSpacing(7)
        toolbar = QHBoxLayout()
        self.browser_heading = self.label("", "panelTitle")
        toolbar.addWidget(self.browser_heading, 1)
        self.star = self.action("Toggle favorite for selected channel", "favorite", self.favorite, text=False)
        toolbar.addWidget(self.star)
        listing.addLayout(toolbar)
        self.search = QLineEdit(placeholderText=self.t("Search channels"))
        self.search.setObjectName("channelSearch")
        self.search.setClearButtonEnabled(True)
        self.search_action = self.search.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.filter)
        listing.addWidget(self.search)
        filters = QHBoxLayout()
        self.category, self.country = QComboBox(), QComboBox()
        self.category.setAccessibleName(self.t("All categories"))
        self.country.setAccessibleName(self.t("All countries"))
        for combo in (self.category, self.country):
            combo.setMinimumWidth(0)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.currentIndexChanged.connect(self.filter)
            filters.addWidget(combo, 1)
        listing.addLayout(filters)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.channel_delegate = ChannelDelegate(self.list)
        self.list.setItemDelegate(self.channel_delegate)
        self.list.verticalScrollBar().valueChanged.connect(lambda _: self.request_logos())
        self.list.itemActivated.connect(lambda item: self.activate(item.data(Qt.ItemDataRole.UserRole)))
        listing.addWidget(self.list, 1)
        self.channel_empty = self.label(name="secondary")
        self.channel_empty.setWordWrap(True)
        self.channel_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        listing.addWidget(self.channel_empty, 1)
        self.count = self.label(name="channelCount")
        listing.addWidget(self.count)
        return self.browser

    def toggle_rail(self):
        if self.width() >= 940:
            self.rail_compact = not self.rail_compact
            self.navigation.show()
        if self.width() < 940:
            # At compact widths the rail stays icon-only to reserve space for video.
            self.navigation.setVisible(self.navigation.isHidden())
        self.sync_rail()

    def sync_rail(self):
        compact = self.width() < 940 or self.rail_compact
        self.navigation.setFixedWidth(58 if compact else 167)
        self.wordmark.setVisible(not compact)
        for button, label in self.rail_buttons.items():
            button.setText("" if compact else self.t(label))

    def toggle_browser(self):
        if not self.isFullScreen():
            self.browser.setVisible(self.browser.isHidden())
            self.settings.setValue("channel_panel", self.browser.isVisible())
            if self.browser.isVisible():
                self.request_logos()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "rail_buttons") and hasattr(self, "wordmark"):
            self.sync_rail()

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
            self.next_programme.clear()
            self.programme_card.hide()
            return
        source, station, _ = self.guide.resolve(entry)
        now = int(time.time())
        rows = self.guide.schedule(source, station, now, now + 86_400) if station else []
        current = next((row for row in rows if row.start <= now < row.stop), None)
        following = next((row for row in rows if row.start > now), None)
        self.programme_card.show()
        self.next_programme.clear()
        self.programme.setText(self.t("No programme information"))
        if current:
            self.programme.setText(f"{self.t('Now')}  {current.title}")
            self.programme_progress.setValue(int(100 * (now - current.start) / (current.stop - current.start)))
            self.programme_progress.show()
        if following:
            clock = datetime.fromtimestamp(following.start).strftime("%H:%M")
            self.next_programme.setText(f"{self.t('Next')}  {clock}  {following.title}")

    def refresh_programme_labels(self):
        self.update_programme()
        if getattr(self, "programme_job", None) or not self.entries:
            return
        from .guide_ui import TimelineTask

        now = int(time.time())
        task = TimelineTask(self.guide, self.entries, now, now + 1)
        self.programme_job = task

        def complete(rows, error):
            self.programme_job = None
            if not error:
                self.programmes = {
                    entry.id: programmes[-1].title
                    for entry, programmes, *_ in rows if programmes
                }
                self.filter()

        task.result.complete.connect(complete, Qt.ConnectionType.QueuedConnection)
        self.pool.start(task)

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
            self.refresh_programme_labels()

    def t(self, text):
        return translate(self.language, text)

    def error_text(self, error, success):
        if isinstance(error, tuple):
            key, details = error
            return f"{self.t(key)} ({details})"
        return self.t(error or success)

    def button(self, label, action):
        button = QPushButton(self.t(label))
        button.clicked.connect(lambda: action())
        return button

    def apply_theme(self):
        theme = self.settings.value("theme", "Dark")
        if theme == "System":
            theme = "Dark" if self.palette().window().color().lightness() < 128 else "Light"
        colors = self.ui_colors = apply_palette(self, theme)
        self.channel_delegate.colors = colors
        self.list.viewport().update()
        self.setWindowIcon(QIcon(str(BRAND_PATH)))
        self.search_action.setIcon(icon("search", colors[3]))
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
            self.status.clear()
            self.video_stack.setCurrentWidget(self.empty_video)

    def select(self, mode):
        self.mode = mode
        self.browser_heading.setText(self.t("Channels" if mode == "Home" else mode))
        for name, button in self.sections.items():
            button.setChecked(name == mode)
        self.reload()

    def reload(self):
        self.entries = self.library.entries()
        for combo, label, field in (
            (self.category, "Category", "category"), (self.country, "Country", "country")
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
            item = QListWidgetItem(channel.name, self.list)
            item.setData(FAVORITE_ROLE, row.favorite)
            item.setData(PROGRAMME_ROLE, self.programmes.get(row.id) or channel.category)
            item.setData(Qt.ItemDataRole.UserRole, row.id)
            item.setToolTip(channel.category)
            item.setData(Qt.ItemDataRole.UserRole + 1, channel.logo)
            item.setIcon(self.logos.icon(channel.logo))
            if row.id == selected:
                self.list.setCurrentItem(item)
        self.count.setText(self.t("{count} channels").format(count=self.list.count()))
        self.channel_empty.setText(self.t("No channels match these filters." if self.entries else "Import a playlist to add channels."))
        self.channel_empty.setVisible(self.list.count() == 0)
        self.list.setVisible(self.list.count() > 0)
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
            self.status.setText(self.t("Video renderer unavailable"))
            return
        self.rerun.stop()
        if not retry:
            self.retries = 0
        self.current, self.recorded = identifier, False
        self.target = name, url, identifier, live
        self.title.setText(name)
        self.title.setToolTip(name)
        self.video_stack.setCurrentWidget(self.video)
        self.update_badges()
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
        self.video_stack.setCurrentWidget(self.empty_video)
        self.update_badges()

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
            self.player_header.show()
            self.status.show()
            self.update_programme()
        else:
            self.old_panels = self.navigation.isVisible(), self.browser.isVisible()
            for widget in (self.navigation, self.browser, self.controls, self.player_header, self.status, self.programme_card):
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

    def display_state(self, buffering):
        if self.state.get("engine_error"):
            label = "Playback could not start. Open Diagnostics for details."
        elif buffering:
            label = "Buffering…"
        else:
            label = "Playing" if self.playback_started else "Connecting…"
        text = self.t(label)
        if self.status.text() != text:
            self.status.setText(text)
        self.update_badges()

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

    def update_badges(self):
        state = self.state or {}
        video = state.get("video_codec") or ""
        height = int(state.get("height") or 0)
        live = bool(
            state.get("video_codec") and self.target[3] and is_web_url(self.target[1])
            and self.engine.property("duration") is None
        )
        quality = "UHD" if height >= 2160 else "FHD" if height >= 1080 else "HD" if height >= 720 else ""
        codec = "HEVC" if "HEVC" in video else "AVC" if "H.264" in video else ""
        for badge, value in zip(self.badges, (self.t("LIVE") if live else "", quality, codec)):
            if badge.text() != value:
                badge.setText(value)
                badge.setVisible(bool(value))
        failed = "stateError" if state.get("engine_error") else "status"
        if self.status.objectName() != failed:
            self.status.setObjectName(failed)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)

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
            status.setText(self.t("Updating source…"))
            dialog.setEnabled(False)
            task = SourceTask(self.library, name, kind, location, identifier)
            key = id(task)
            self.tasks[key] = task

            def finished(_, error):
                self.tasks.pop(key, None)
                dialog.setEnabled(True)
                status.setText(self.error_text(error, "Source updated"))
                refresh_list()
                self.reload()
                self.refresh_programme_labels()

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
                location, _ = QFileDialog.getOpenFileName(dialog, self.t("Import IPTV playlist"), location, self.t("Playlists (*.json *.m3u *.m3u8)"))
                if not location:
                    return
                name = name or Path(location).stem
            else:
                location, ok = QInputDialog.getText(dialog, self.t("Source address"), self.t("HTTP or HTTPS URL"), text=location)
                if not ok or not location.strip():
                    return
            name, ok = QInputDialog.getText(dialog, self.t("Source name"), self.t("Name"), text=name)
            if ok and name.strip():
                submit(name.strip(), kind, location.strip(), identifier)

        def refresh():
            if row := current():
                submit(row[1], row[2], row[3], row[0])

        def remove():
            if (row := current()) and QMessageBox.question(
                dialog, self.t("Remove source"), self.t("Remove this source and its channels?")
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
        dialog.setWindowTitle(self.t("Playback diagnostics"))
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        lines = [f"{self.t('Engine')}: {self.engine.property('mpv-version') or 'libmpv'}",
                 f"{self.t('Reconnect attempts')}: {self.retries}"]
        if self.state:
            lines.extend(f"{key}: {value}" for key, value in self.state.items() if value is not None)
            for key in ("video-bitrate", "audio-bitrate", "cache-buffering-state", "decoder-frame-drop-count"):
                if value := self.engine.property(key):
                    lines.append(f"{key}: {value}")
        dialog.setText("\n".join(lines))
        dialog.exec()

    def closeEvent(self, event):
        self.rerun.stop()
        self.settings.setValue("rail_compact", self.rail_compact)
        if not self.isFullScreen():
            self.settings.setValue("geometry", self.saveGeometry())
            if self.browser.isVisible():
                self.settings.setValue("channel_width", self.browser.width())
        super().closeEvent(event)
