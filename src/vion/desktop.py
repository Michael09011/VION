"""VION desktop workspace built around the verified native player."""
from pathlib import Path
from sqlite3 import Error as DatabaseError
from datetime import datetime
from dataclasses import dataclass, replace
import unicodedata
import time
from math import ceil

from PySide6.QtCore import QUrl, QEvent, QLibraryInfo, QObject, QRunnable, QSettings, QSize, QStandardPaths, QThreadPool, QTimer, QTranslator, Qt, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
    QProgressBar, QSizePolicy, QSlider, QSplitter, QStackedWidget, QStatusBar, QPlainTextEdit, QVBoxLayout, QWidget,
)

from .about import AboutMenu
from .app import Window
from .playback_health import FrameWatch, RETRY_STATUSES, quick_decoder_mode, retry_delay
from .appearance import BRAND_PATH, FAVORITE_ROLE, PROGRAMME_ROLE, PLAYING_ROLE, ChannelDelegate, apply_palette
from .epg import Guide
from .backup import backup_folder, export_backup, read_backup, remove_playlist, restore
from .userdata import Settings, legacy_preferences, open_profile, profile_path
from .icons import icon
from .i18n import translate
from .library import is_web_url, fetch_playlist
from .source_ui import PlaylistPage, format_label

import httpx
from .logos import Logos
from .mpv import AUTO_DECODER, DECODERS, WINDOWS, Engine

class Result(QObject):
    complete = Signal(object, object)


class SourceTask(QRunnable):
    def __init__(self, library, name, kind, location, source_id, expected="auto", headers=None):
        super().__init__()
        self.result = Result()
        self.library = library
        self.fields = name, kind, location, source_id, expected, headers or {}

    def run(self):
        name, kind, location, source_id, expected, headers = self.fields
        try:
            playlist = fetch_playlist(kind, location, name, expected)
            identifier = self.library.save(
                name, kind, location, playlist.channels, source_id,
                format_=playlist.format, expected=expected, headers=headers, skipped=playlist.skipped,
            )
        except httpx.HTTPStatusError as error:
            problem = f"HTTP {error.response.status_code}"
        except httpx.RequestError as error:
            problem = f"Network error ({type(error).__name__})"
        except FileNotFoundError:
            problem = "Playlist file was not found"
        except (OSError, UnicodeError):
            problem = "Playlist file could not be read"
        except ValueError as error:
            problem = str(error)
        except Exception as error:
            problem = f"Source update failed ({type(error).__name__})"
        else:
            self.result.complete.emit(identifier, None)
            return
        if source_id is not None:
            self.library.source_error(source_id, problem)
        self.result.complete.emit(None, problem)


def panel(name):
    frame = QFrame()
    frame.setObjectName(name)
    return frame, QVBoxLayout(frame)


@dataclass
class FullscreenState:
    previous_window_state: Qt.WindowState
    panels: tuple
    splitter_sizes: list[int]
    workspace_page: int
    controls_index: int
    margins: object
    spacing: int
    status_bar: QStatusBar | None
    video_options: dict[str, str]


class Desktop(Window):
    def __init__(self, items, args, library=None):
        self.fullscreen_state = None
        self.fullscreen_pointer = None
        self.library = library if library is not None else open_profile(profile_path(), legacy_preferences())
        self.settings = QSettings() if library is not None else Settings(self.library)
        self.language = self.settings.value("language", "en")
        decoder = args.decoder or self.settings.value("decoder", AUTO_DECODER)
        if decoder not in DECODERS:
            decoder = AUTO_DECODER
        self.decoder = decoder
        self.frame_watch = FrameWatch()
        self.retry_after_until = None
        self.retry_due = None
        self.initial_items = items
        self.guide = Guide(self.library)
        self.current = None
        self.entries = []
        self.favorite_order = {}
        self.playlists = {}
        self.selected_source = None
        self.restored_preferences = False
        self.pending_sources = set()
        self.playing_source = None
        self.mode = "Home"
        self.tasks = {}
        self.recorded = False
        self.retries = 0
        self.rerun = QTimer()
        self.rerun.setSingleShot(True)
        self.rerun.timeout.connect(self.reconnect)
        super().__init__(Engine(decoder), items, args)
        self.engine.observe_decoder_log()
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
        self.install_translator()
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
        self.about_menu = AboutMenu(self)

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
        self.workspace_pages = QStackedWidget()
        self.workspace_pages.addWidget(self.build_player())
        self.playlist_page = PlaylistPage(self)
        self.workspace_pages.addWidget(self.playlist_page)
        self.split.addWidget(self.workspace_pages)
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
        self.fullscreen_timer = QTimer(self, interval=3000, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self.fullscreen_timer.timeout.connect(self.hide_controls)
        self.video.setMouseTracking(True)
        self.video.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def label(self, text="", name=""):
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setObjectName(name)
        return label

    def action(self, label, glyph, handler, *, kind="quiet", text=True):
        button = self.button(label if text else "", handler)
        button.setObjectName(kind)
        button.setProperty("i18n_hint", label)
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
            ("Programme guide", "guide", self.open_guide),
        ):
            button = self.action(label, glyph, callback, kind="rail")
            self.rail_buttons[button] = label
            nav.addWidget(button)
        nav.addSpacing(7)
        heading = QHBoxLayout()
        self.playlist_heading = self.translated_label("Playlists", "eyebrow")
        heading.addWidget(self.playlist_heading, 1)
        heading.addWidget(self.action("Add playlist", "add", self.add_playlist, text=False))
        nav.addLayout(heading)
        self.playlist_rail = QListWidget()
        self.playlist_rail.setObjectName("playlistRail")
        self.playlist_rail.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.playlist_rail.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.playlist_rail.customContextMenuRequested.connect(self.playlist_menu)
        self.playlist_rail.itemClicked.connect(lambda item: self.select_source(item.data(Qt.ItemDataRole.UserRole)))
        nav.addWidget(self.playlist_rail, 1)
        for label, glyph, callback in (
            ("Playlist management", "sources", self.sources),
            ("Diagnostics", "diagnostics", self.diagnostics), ("Settings", "settings", self.preferences),
        ):
            button = self.action(label, glyph, callback, kind="rail")
            self.rail_buttons[button] = label
            nav.addWidget(button)
        return self.navigation

    def build_player(self):
        center = QWidget()
        body = self.player_body = QVBoxLayout(center)
        body.setContentsMargins(14, 12, 14, 12)
        body.setSpacing(8)
        self.player_header = QWidget()
        header = QHBoxLayout(self.player_header)
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self.action("Toggle sidebar", "sidebar", self.toggle_rail, text=False))
        title_group = QWidget()
        title_layout = QVBoxLayout(title_group)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(0)
        self.source_title = self.label("", "eyebrow")
        self.source_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_layout.addWidget(self.source_title)
        self.title = self.label(self.t("Home"), "title")
        title_layout.addWidget(self.title)
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        header.addWidget(title_group, 1)
        self.decoder_button = self.button("", self.toggle_decoder)
        self.decoder_button.setObjectName("decoderBadge")
        self.decoder_button.setAccessibleName(self.t("Toggle hardware/software decoder"))
        self.badges = [self.label(name="liveBadge"), self.label(name="badge"),
                       self.label(name="badge"), self.decoder_button]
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
        message = self.translated_label("Choose a channel or add an IPTV source.", "secondary")
        message.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        message.setWordWrap(True)
        empty.addWidget(message, 0, Qt.AlignmentFlag.AlignHCenter)
        empty.addWidget(self.button("Add playlist", self.add_playlist), 0, Qt.AlignmentFlag.AlignHCenter)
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
        self.volume_slider.setProperty("i18n_accessibility", "Volume")
        self.volume_slider.setAccessibleName(self.t("Volume"))
        self.volume_slider.setFixedWidth(73)
        self.volume_slider.setValue(self.settings.value("volume", 80, type=int))
        self.volume_slider.valueChanged.connect(self.volume)
        controls.addWidget(self.volume_slider)
        controls.addStretch()
        playback_menu = self.playback_button = QPushButton(self.t("Playback"))
        playback_menu.setProperty("i18n_text", "Playback")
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
        listing.addLayout(toolbar)
        self.search = QLineEdit(placeholderText=self.t("Search channels"))
        self.search.setProperty("i18n_placeholder", "Search channels")
        self.search.setObjectName("channelSearch")
        self.search.setClearButtonEnabled(True)
        self.search_action = self.search.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.filter)
        listing.addWidget(self.search)
        filters = QHBoxLayout()
        self.category, self.country = QComboBox(), QComboBox()
        for combo, key in ((self.category, "All categories"), (self.country, "All countries")):
            combo.setProperty("i18n_accessibility", key)
            combo.setAccessibleName(self.t(key))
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
        self.channel_delegate.favorite_clicked.connect(self.toggle_channel_favorite, Qt.ConnectionType.QueuedConnection)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.channel_menu)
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
        if self.fullscreen_state is not None:
            return
        if self.width() >= 940:
            self.rail_compact = not self.rail_compact
            self.navigation.show()
        if self.width() < 940:
            # At compact widths the rail stays icon-only to reserve space for video.
            self.navigation.setVisible(self.navigation.isHidden())
        self.sync_rail()

    def sync_rail(self):
        compact = self.width() < 940 or self.rail_compact
        if compact:
            self.navigation.setMinimumWidth(58)
            self.navigation.setMaximumWidth(58)
        else:
            self.navigation.setMinimumWidth(170)
            self.navigation.setMaximumWidth(280)
        self.playlist_heading.setVisible(not compact)
        if getattr(self, "rail_icons", None) != compact:
            self.rail_icons = compact
            self.populate_playlist_rail()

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
        if label:
            button.setProperty("i18n_text", label)
        button.clicked.connect(lambda: action())
        return button

    def translated_label(self, key, name=""):
        label = self.label(self.t(key), name)
        label.setProperty("i18n_text", key)
        return label

    def install_translator(self):
        app = QApplication.instance()
        app.removeTranslator(self.qt_translator)
        if self.language in {"ko", "ja"} and self.qt_translator.load(
            f"qtbase_{self.language}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        ):
            app.installTranslator(self.qt_translator)

    def apply_language(self, language):
        if language == self.language or language not in {"en", "ko", "ja"}:
            return
        self.language = language
        self.install_translator()
        for obj in self.findChildren(QObject):
            if key := obj.property("i18n_text"):
                obj.setText(self.t(key))
            if key := obj.property("i18n_hint"):
                obj.setToolTip(self.t(key))
                obj.setAccessibleName(self.t(key))
            if key := obj.property("i18n_accessibility"):
                obj.setAccessibleName(self.t(key))
            if key := obj.property("i18n_placeholder"):
                obj.setPlaceholderText(self.t(key))
        self.decoder_button.setAccessibleName(self.t("Toggle hardware/software decoder"))
        if self.state is None:
            self.title.setText(self.t("Home"))
        self.playlist_page.retranslate()
        self.sync_rail()
        self.reload()
        self.update_programme()
        if self.state is not None:
            self.display_state(self.engine.property("paused-for-cache") == "yes")

    def apply_theme(self):
        theme = self.settings.value("theme", "Dark")
        if theme == "System":
            theme = "Dark" if self.palette().window().color().lightness() < 128 else "Light"
        colors = self.ui_colors = apply_palette(self, theme)
        self.channel_delegate.colors = colors
        self.list.viewport().update()
        self.setWindowIcon(QIcon(str(BRAND_PATH)))
        self.search_action.setIcon(icon("search", colors[3]))
        self.populate_playlist_rail()
        for button, glyph in self.icon_buttons.items():
            button.setIcon(icon(glyph, colors[2]))

    def on_ready(self):
        if self.initial_items:
            name, url, *options = self.initial_items[0]
            QTimer.singleShot(0, lambda: self.start(name, url, headers=options[0] if options else {}))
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

    def scope(self):
        if self.mode == "Favorites":
            return [entry for entry in self.entries if entry.favorite]
        if self.mode == "Channels":
            return self.entries
        return [entry for entry in self.entries if entry.source_id == self.selected_source]

    def select(self, mode):
        self.workspace_pages.setCurrentIndex(0)
        self.mode = mode
        self.reload()

    def select_source(self, identifier):
        if identifier in self.playlists:
            self.selected_source = identifier
            self.settings.setValue("selected_playlist", identifier)
            self.select("Playlist")

    def populate_playlist_rail(self):
        if not hasattr(self, "playlist_rail"):
            return
        self.playlist_rail.clear()
        compact = getattr(self, "rail_icons", False)
        for source in self.playlists.values():
            label = f"{'★ ' if source.favorite else ''}{source.name}   {format_label(source)}"
            item = QListWidgetItem("" if compact else label, self.playlist_rail)
            item.setData(Qt.ItemDataRole.UserRole, source.id)
            item.setToolTip(label)
            if compact and hasattr(self, "ui_colors"):
                item.setIcon(icon("sources", self.ui_colors[2]))
            if self.mode == "Playlist" and source.id == self.selected_source:
                self.playlist_rail.setCurrentItem(item)

    def playlist_menu(self, point):
        item = self.playlist_rail.itemAt(point)
        if not item:
            return
        source = self.playlists[item.data(Qt.ItemDataRole.UserRole)]
        if source.id in self.pending_sources:
            return
        menu = QMenu(self)
        for label, action in (
            ("Rename", lambda: self.edit_playlist(source, True)), ("Refresh", lambda: self.refresh_source(source)),
            ("Remove playlist favorite" if source.favorite else "Favorite playlist", lambda: self.favorite_playlist(source)),
            ("Edit", lambda: self.edit_playlist(source)), ("Remove", lambda: self.remove_source(source)),
        ):
            menu.addAction(self.t(label), action)
        menu.exec(self.playlist_rail.viewport().mapToGlobal(point))

    def favorite_playlist(self, source):
        self.library.toggle_playlist_favorite(source.id)
        self.reload()

    def reload(self):
        self.entries = self.library.entries()
        self.favorite_order = {identifier: position for position, identifier in enumerate(self.library.favorites())}
        self.playlists = {source.id: source for source in self.library.playlists()}
        if self.selected_source not in self.playlists:
            saved = self.settings.value("selected_playlist", type=int)
            self.selected_source = saved if saved in self.playlists else next(iter(self.playlists), None)
        selected = self.playlists.get(self.selected_source)
        label = selected.name if selected and self.mode != "Channels" else self.t("Channels")
        self.source_title.setText(label)
        self.source_title.setToolTip(label)
        self.browser_heading.setText(label if self.mode in {"Playlist", "Home", "Channels"} else self.t(self.mode))
        self.browser_heading.setToolTip(label)
        for name, button in self.sections.items():
            button.setChecked(name == self.mode)
        self.populate_playlist_rail()
        self.playlist_page.update_rows(self.playlists.values())
        for combo, label, field in (
            (self.category, "Category", "category"), (self.country, "Country", "country")
        ):
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(self.t(label), "")
            for value in sorted({getattr(entry.channel, field) for entry in self.scope()} - {""}):
                combo.addItem(self.category_label(value) if field == "category" else value, value)
            combo.setCurrentIndex(max(0, combo.findData(current)))
            combo.blockSignals(False)
        self.filter()

    def category_label(self, value):
        return " · ".join(self.t(part.strip()) for part in value.split(";") if part.strip())

    def filter(self):
        query = self.search.text().strip().casefold()
        category, country = self.category.currentData(), self.country.currentData()
        rows = [
            row for row in self.scope() if
            (not category or row.channel.category == category)
            and (not country or row.channel.country == country)
            and (not query or query in self.channel_search_text(row))
            and (self.mode != "Recent" or row.watched is not None)
        ]
        if self.mode == "Recent":
            rows.sort(key=lambda row: row.watched, reverse=True)
        elif self.mode == "Favorites":
            rows.sort(key=lambda row: self.favorite_order.get(row.id, len(self.favorite_order)))
        elif self.mode == "Home":
            rows.sort(key=lambda row: (not row.channel.featured, row.channel.name.casefold()))
        else:
            rows.sort(key=lambda row: row.channel.name.casefold())
        current = self.list.currentItem()
        selected = current.data(Qt.ItemDataRole.UserRole) if current else self.current
        self.list.clear()
        for row in rows:
            channel = row.channel
            item = QListWidgetItem(channel.name, self.list)
            item.setData(FAVORITE_ROLE, row.favorite)
            subtitle = self.programmes.get(row.id) or self.category_label(channel.category)
            source = self.playlists.get(row.source_id)
            if self.mode == "Favorites" and source:
                subtitle = " · ".join(part for part in (source.name, subtitle) if part)
            item.setData(PROGRAMME_ROLE, subtitle)
            item.setData(Qt.ItemDataRole.UserRole, row.id)
            item.setToolTip("\n".join(part for part in (channel.name, subtitle) if part))
            item.setData(PLAYING_ROLE, row.id == self.current and self.state is not None)
            item.setData(Qt.ItemDataRole.UserRole + 1, channel.logo)
            item.setIcon(self.logos.icon(channel.logo))
            if row.id == selected:
                self.list.setCurrentItem(item)
        self.count.setText(self.t("{count} channels").format(count=self.list.count()))
        self.channel_empty.setText(self.t("No channels match these filters." if self.entries else "Import a playlist to add channels."))
        self.channel_empty.setVisible(self.list.count() == 0)
        self.list.setVisible(self.list.count() > 0)
        QTimer.singleShot(0, self.request_logos)

    def channel_search_text(self, row):
        source = self.playlists.get(row.source_id)
        text = f"{row.channel.name} {row.channel.category}"
        if source and self.mode == "Favorites":
            text += f" {source.name}"
        return text.casefold()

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

    def toggle_channel_favorite(self, identifier):
        self.library.toggle_favorite(identifier)
        self.reload()

    def channel_menu(self, point):
        item = self.list.itemAt(point)
        if not item:
            return
        self.list.setCurrentItem(item)
        identifier = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        label = "Remove from favorites" if item.data(FAVORITE_ROLE) else "Add to favorites"
        menu.addAction(self.t(label), lambda: self.toggle_channel_favorite(identifier))
        if self.mode == "Favorites":
            for label, offset in (("Move favorite up", -1), ("Move favorite down", 1)):
                menu.addAction(self.t(label), lambda direction=offset: self.move_favorite(identifier, direction))
        menu.exec(self.list.viewport().mapToGlobal(point))

    def move_favorite(self, identifier, offset):
        self.library.move_favorite(identifier, offset)
        self.reload()

    def media_for(self, entry):
        source = self.playlists.get(entry.source_id)
        defaults = source.headers if source else {}
        if entry.channel.url:
            return entry.channel.url, defaults | entry.channel.headers
        def normalized(name):
            return " ".join(unicodedata.normalize("NFKC", name).casefold().split())

        for alias in [*entry.channel.aliases, entry.channel.name]:
            name = normalized(alias)
            matches = {
                other.channel.url: other for other in self.entries
                if other.channel.url and other.source_id != entry.source_id
                and name in {normalized(candidate) for candidate in [other.channel.name, *other.channel.aliases]}
            }
            if len(matches) == 1:
                match = next(iter(matches.values()))
                provider = self.playlists.get(match.source_id)
                return match.channel.url, (provider.headers if provider else {}) | match.channel.headers | defaults
        return "", {}

    def activate(self, identifier):
        entry = next((entry for entry in self.entries if entry.id == identifier), None)
        if entry:
            url, headers = self.media_for(entry)
            if not url:
                self.status.setText(self.t("No matching stream in your playlists"))
                return
            self.start(entry.channel.name, url, entry.id, live=entry.channel.live,
                       source=entry.source_id, headers=headers)

    def start(self, name, url, identifier=None, *, live=False, retry=False, source=None, headers=None):
        if not self.video.renderer:
            self.status.setText(self.t("Video renderer unavailable"))
            return
        self.cancel_reconnect()
        self.frame_watch = FrameWatch()
        self.retry_after_until = None
        if not retry:
            self.retries = 0
            if self.engine.decoder != self.decoder:
                self.set_decoder(self.decoder, persist=False)
        self.current, self.recorded = identifier, False
        self.playing_source = source
        self.target = name, url, identifier, live, source, headers or {}
        self.title.setText(name)
        self.title.setToolTip(name)
        self.workspace_pages.setCurrentIndex(0)
        self.video_stack.setCurrentWidget(self.video)
        self.update_badges()
        self.update_programme()
        playback = self.library.playback(identifier)
        if "aspect" in playback:
            playback["video-aspect-override"] = playback.pop("aspect")
        self.items = [(name, url, headers or {}, playback)]
        self.play(0)
        self.filter()
        self.video.setFocus()

    def step(self, direction):
        source = self.playing_source if self.playing_source is not None else self.selected_source
        if self.mode == "Favorites":
            favorite_ids = [self.list.item(index).data(Qt.ItemDataRole.UserRole) for index in range(self.list.count())]
            entries = {entry.id: entry for entry in self.entries}
            rows = [entries[identifier] for identifier in favorite_ids if self.media_for(entries[identifier])[0]]
        else:
            rows = [entry for entry in self.entries if entry.source_id == source and self.media_for(entry)[0]]
        if rows:
            cursor = next((index for index, entry in enumerate(rows) if entry.id == self.current), None)
            index = (cursor + direction) % len(rows) if cursor is not None else (0 if direction > 0 else len(rows) - 1)
            self.activate(rows[index].id)

    def pause(self):
        if self.state:
            self.engine.command("cycle", "pause")

    def stop(self):
        self.cancel_reconnect()
        self.frame_watch = FrameWatch()
        self.state = None
        self.engine.command("stop")
        self.status.setText(self.t("Stopped"))
        if self.fullscreen_state is None:
            self.video_stack.setCurrentWidget(self.empty_video)
        self.update_badges()
        self.filter()

    def volume(self, value):
        self.engine.command("set", "volume", str(value))
        self.settings.setValue("volume", value)

    def fullscreen(self):
        if self.isFullScreen():
            self.leave_fullscreen()
        else:
            self.showFullScreen()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() != QEvent.Type.WindowStateChange or not hasattr(self, "fullscreen_timer"):
            return
        if self.isFullScreen() and self.fullscreen_state is None:
            self.enter_fullscreen_layout(event.oldState())
        elif not self.isFullScreen() and self.fullscreen_state is not None:
            self.restore_window_layout()

    def enter_fullscreen_layout(self, previous_window_state):
        body = self.player_body
        bar = self.findChild(QStatusBar)
        chrome = (self.navigation, self.browser, self.player_header, self.status, self.programme_card)
        video_options = {}
        for option, fullscreen_value in (
            ("video-aspect-override", "no"), ("background", "color"), ("background-color", "#000000"),
        ):
            previous = self.engine.property(f"options/{option}")
            if previous is not None and previous != fullscreen_value:
                video_options[option] = previous
                self.engine.command("set", f"options/{option}", fullscreen_value)
        self.fullscreen_state = FullscreenState(
            previous_window_state, tuple((widget, not widget.isHidden()) for widget in chrome),
            self.split.sizes(), self.workspace_pages.currentIndex(), body.indexOf(self.controls),
            body.contentsMargins(), body.spacing(), bar if bar and bar.isVisible() else None,
            video_options,
        )

        self.workspace_pages.setCurrentIndex(0)
        self.video_stack.setCurrentWidget(self.video)
        for widget in chrome:
            widget.hide()
        if self.fullscreen_state.status_bar:
            self.fullscreen_state.status_bar.hide()
        body.removeWidget(self.controls)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.video_stack.setStyleSheet(
            "QStackedWidget { background: #000000; border: 0; border-radius: 0; padding: 0; }"
        )
        self.controls.setObjectName("fullscreenControls")
        self.controls.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.controls.setStyleSheet(
            "QWidget#fullscreenControls { background: rgba(0, 0, 0, 180); border: 0; "
            "border-radius: 0; padding: 0; }"
        )
        self.controls.layout().setSpacing(0)
        self.aspect_menu.setEnabled(False)
        self.always_on_top_action.setEnabled(False)
        self.mini_player_action.setEnabled(False)
        self.fullscreen_pointer = None
        QApplication.instance().installEventFilter(self)
        self.video.setFocus()
        self.reveal_fullscreen_controls()

    def restore_window_layout(self):
        state = self.fullscreen_state
        self.fullscreen_state = None
        self.fullscreen_timer.stop()
        QApplication.instance().removeEventFilter(self)
        self.video.unsetCursor()
        self.video_stack.setStyleSheet("")
        self.controls.hide()
        self.controls.setStyleSheet("")
        self.controls.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.controls.setObjectName("")
        self.controls.layout().setSpacing(6)
        self.player_body.setContentsMargins(state.margins)
        self.player_body.setSpacing(state.spacing)
        self.player_body.insertWidget(state.controls_index, self.controls)
        self.controls.show()
        for widget, shown in state.panels:
            widget.setVisible(shown)
        self.split.setSizes(state.splitter_sizes)
        if state.status_bar and self.about_menu.notice_timer.isActive():
            state.status_bar.show()
        self.workspace_pages.setCurrentIndex(state.workspace_page)
        if self.state is None:
            self.video_stack.setCurrentWidget(self.empty_video)
        for option, value in state.video_options.items():
            self.engine.command("set", f"options/{option}", value)
        self.aspect_menu.setEnabled(True)
        self.always_on_top_action.setEnabled(True)
        self.mini_player_action.setEnabled(True)
        self.update_programme()
        if self.video.isVisible():
            self.video.setFocus()

    def position_fullscreen_controls(self):
        bounds = self.video_stack.geometry()
        height = min(self.controls.sizeHint().height(), bounds.height())
        self.controls.setGeometry(bounds.x(), bounds.bottom() - height + 1, bounds.width(), height)
        self.controls.raise_()

    def reveal_fullscreen_controls(self):
        self.video.unsetCursor()
        self.position_fullscreen_controls()
        self.controls.show()
        self.fullscreen_timer.start()

    def eventFilter(self, watched, event):
        if self.fullscreen_state is not None:
            if watched is self.video_stack and event.type() == QEvent.Type.Resize:
                self.position_fullscreen_controls()
            elif event.type() in (QEvent.Type.MouseMove, QEvent.Type.HoverMove, QEvent.Type.MouseButtonPress):
                if isinstance(watched, QWidget) and (
                    self.video_stack.parentWidget().isAncestorOf(watched)
                    or watched is self.playback_popup or self.playback_popup.isAncestorOf(watched)
                ):
                    point = event.globalPosition().toPoint()
                    if point != self.fullscreen_pointer or event.type() == QEvent.Type.MouseButtonPress:
                        self.fullscreen_pointer = point
                        self.reveal_fullscreen_controls()
        return super().eventFilter(watched, event)

    def playback_menu(self, parent):
        menu = self.playback_popup = QMenu(parent)
        def translated_action(parent_menu, label, handler):
            action = parent_menu.addAction(self.t(label), handler)
            action.setProperty("i18n_text", label)
            return action

        aspect = self.aspect_menu = menu.addMenu(self.t("Aspect ratio"))
        aspect.menuAction().setProperty("i18n_text", "Aspect ratio")
        for label, value in (("Original", "no"), ("16:9", "16:9"), ("4:3", "4:3")):
            translated_action(aspect, label, lambda mode=value: self.set_channel_playback("aspect", mode))
        for label, kind, key in (("Video track", "video", "vid"), ("Audio track", "audio", "aid"), ("Subtitle track", "sub", "sid")):
            tracks = menu.addMenu(self.t(label))
            tracks.menuAction().setProperty("i18n_text", label)
            tracks.aboutToShow.connect(lambda sub=tracks, media=kind, option=key: self.fill_tracks(sub, media, option))
        favorite = menu.addAction(self.t("Add to favorites"), lambda: self.toggle_channel_favorite(self.current))

        def update_favorite_action():
            entry = next((entry for entry in self.entries if entry.id == self.current), None)
            favorite.setEnabled(entry is not None and self.state is not None)
            favorite.setText(self.t("Remove from favorites" if entry and entry.favorite else "Add to favorites"))

        menu.aboutToShow.connect(update_favorite_action)
        self.always_on_top_action = translated_action(menu, "Toggle always on top", self.toggle_top)
        self.mini_player_action = translated_action(menu, "Mini player", self.mini_player)
        return menu

    def fill_tracks(self, menu, kind, option):
        menu.clear()
        menu.addAction(self.t("Automatic"), lambda: self.set_channel_playback(option, "auto"))
        menu.addAction(self.t("Off"), lambda: self.set_channel_playback(option, "no"))
        count = int(self.engine.property("track-list/count") or 0)
        for index in range(count):
            prefix = f"track-list/{index}/"
            if self.engine.property(prefix + "type") != kind:
                continue
            identifier = self.engine.property(prefix + "id")
            label = self.engine.property(prefix + "title") or self.engine.property(prefix + "lang") or identifier
            if identifier:
                menu.addAction(label, lambda value=identifier: self.set_channel_playback(option, value))

    def set_channel_playback(self, option, value):
        self.engine.command("set", "video-aspect-override" if option == "aspect" else option, value)
        if self.current is not None and self.state is not None:
            self.library.set_playback(self.current, option, value)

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
        if self.playback_popup.isVisible():
            self.playback_popup.close()
        self.controls.hide()
        self.video.setCursor(Qt.CursorShape.BlankCursor)

    def leave_fullscreen(self):
        if self.isFullScreen():
            if self.fullscreen_state and self.fullscreen_state.previous_window_state & Qt.WindowState.WindowMaximized:
                self.showMaximized()
            else:
                self.showNormal()

    def cancel_reconnect(self):
        self.rerun.stop()
        self.retry_due = None

    def set_decoder(self, decoder, *, persist):
        if decoder not in DECODERS:
            return False
        try:
            self.engine.switch_decoder(decoder)
        except RuntimeError:
            self.status.setText(self.t("The decoder could not be changed."))
            return False
        if persist:
            self.decoder = decoder
            self.settings.setValue("decoder", decoder)
        self.frame_watch = FrameWatch()
        if self.state:
            self.state.pop("hwdec", None)
            self.state.pop("software_fallback", None)
            self.state.pop("hardware_decode_error", None)
            self.state["decoder_mode"] = decoder
            self.state["video_stalled"] = False
        self.update_badges()
        return True

    def toggle_decoder(self):
        if self.state:
            running = self.playback_started and not self.state.get("engine_error")
            actual = (self.state.get("hwdec") or self.engine.property("hwdec-current")) if running else None
            mode = quick_decoder_mode(actual, self.engine.decoder, AUTO_DECODER)
            restart = bool(
                (self.state.get("engine_error") or self.state.get("video_stalled"))
                and getattr(self, "target", None) and not self.state.get("http_status")
                and not self.rerun.isActive() and self.engine.property("pause") != "yes"
            )
            if self.set_decoder(mode, persist=False) and restart:
                name, url, identifier, live, source, headers = self.target
                self.start(name, url, identifier, live=live, retry=True, source=source, headers=headers)

    def display_state(self, buffering):
        if self.rerun.isActive():
            seconds = max(1, ceil(self.rerun.remainingTime() / 1000))
            key = "Server rate limit · retry in {seconds}s" if self.state.get("http_status") == 429 else "Reconnecting in {seconds}s"
            text = self.t(key).format(seconds=seconds)
        elif self.state.get("engine_error"):
            text = self.t("Playback stopped. Open Diagnostics for details.")
            if http_status := self.state.get("http_status"):
                text = f"HTTP {http_status} · {text}"
        elif self.state.get("video_stalled"):
            text = self.t("Video stalled. Open Diagnostics for details.")
        elif buffering:
            text = self.t("Buffering…")
        elif self.playback_started and self.engine.property("pause") == "yes":
            text = self.t("Paused")
        else:
            text = self.t("Playing" if self.playback_started else "Connecting…")
        if self.status.text() != text:
            self.status.setText(text)
        self.update_badges()

    def inspect(self):
        super().inspect()
        if self.state is None or not hasattr(self, "target"):
            return
        now = time.monotonic()
        prop = self.engine.property
        paused = prop("pause") == "yes"
        video_selected = prop("vid")
        expecting_video = bool(self.state["media_opened"] and video_selected not in (None, "", "no"))
        stalled = self.frame_watch.observe(
            now, self.video.last_frame_at, expected=expecting_video,
            observing=self.video.isVisible() and not self.isMinimized() and not paused
        )
        self.state["video_stalled"] = stalled
        rendered = self.video.last_frame_at
        self.state["video_output"] = bool(rendered is not None and rendered >= self.started and not stalled and expecting_video)
        self.state["decoder_mode"] = self.engine.decoder
        if self.playback_started and not self.recorded:
            self.recorded = True
            self.state["startup_seconds"] = round(now - self.started, 3)
            if self.current is not None:
                self.settings.setValue("last_channel", self.current)
                self.library.watched(self.current)
                self.reload()
        status = self.state.get("http_status")
        url = self.target[1]
        new_problem = bool(
            stalled or self.state.get("engine_error") and (
                self.state.get("network_error") == "Network timeout" or status in RETRY_STATUSES
            )
        )
        if not (self.target[3] and is_web_url(url) and not paused and new_problem
                and self.settings.value("reconnect", True, type=bool)):
            self.cancel_reconnect()
        else:
            delay_header = max(0, self.retry_after_until - now) if self.retry_after_until is not None and status in (429, 503) else None
            delay = retry_delay(self.retries, status, delay_header)
            if delay is None:
                self.cancel_reconnect()
            elif not self.rerun.isActive():
                self.retry_due = now + delay
                self.rerun.start(ceil(delay * 1000))
            elif self.retry_after_until is not None and self.retry_after_until > self.retry_due and status in (429, 503):
                self.retry_due = self.retry_after_until
                self.rerun.start(max(1, ceil((self.retry_due - now) * 1000)))
        self.display_state(prop("paused-for-cache") == "yes")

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
        width = int(state.get("width") or 0)
        resolution = f"{width}×{height}" if width and height else quality
        hardware = state.get("hwdec") if not state.get("engine_error") else None
        decoder = "HW" if hardware and hardware != "no" else "SW" if hardware == "no" else ""
        if decoder == "SW" and state.get("software_fallback"):
            decoder = "HW → SW"
        hint = self.t("Toggle hardware/software decoder")
        mode = getattr(self.engine, "decoder", None)
        if mode:
            preference = {"videotoolbox": "Automatic", AUTO_DECODER: "Automatic",
                          "no": "Software only", "hardware-only": "Hardware only"}.get(mode, mode)
            hint += " · " + self.t(preference)
        if hardware:
            hint += " · " + hardware
        self.decoder_button.setToolTip(hint)
        selected_badge = {AUTO_DECODER: "AUTO", "videotoolbox": "AUTO",
                          "hardware-only": "HW", "no": "SW"}.get(mode, "HW/SW")
        decoder_label = decoder or (selected_badge if self.state else "")
        for badge, value in zip(self.badges, (self.t("LIVE") if live else "", resolution, codec, decoder_label)):
            if badge.text() != value:
                badge.setText(value)
                badge.setVisible(bool(value))
        failed = "stateError" if state.get("engine_error") or state.get("video_stalled") else "status"
        if self.status.objectName() != failed:
            self.status.setObjectName(failed)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)

    def reconnect(self):
        self.retry_due = None
        if self.state and self.settings.value("reconnect", True, type=bool) and self.engine.property("pause") != "yes":
            self.retries += 1
            name, url, identifier, live, source, headers = self.target
            self.start(name, url, identifier, live=live, retry=True, source=source, headers=headers)

    def sources(self):
        self.workspace_pages.setCurrentWidget(self.playlist_page)
        self.playlist_page.open_list()

    def add_playlist(self):
        self.edit_playlist()

    def edit_playlist(self, source=None, rename=False):
        if source and source.id in self.pending_sources:
            return
        self.workspace_pages.setCurrentWidget(self.playlist_page)
        self.playlist_page.edit(source, rename)

    def remove_source(self, source):
        if source.id in self.pending_sources:
            return
        if QMessageBox.question(
            self, self.t("Remove source"), self.t("Remove this source and its channels?")
        ) == QMessageBox.StandardButton.Yes:
            try:
                remove_playlist(self.library, source.id, backup=self.settings.value("backup/automatic", True, type=bool))
            except (OSError, ValueError, DatabaseError):
                self.data_error()
                return
            if self.playing_source == source.id:
                self.stop()
            self.reload()

    def data_error(self):
        QMessageBox.warning(self, self.t("Data management"),
                            self.t("The data operation failed. Check the file and try again."))

    def export_data(self, source=None):
        playlist = source is not None
        title = "Export playlist" if playlist else "Full backup"
        suffix = ".vionplaylist" if playlist else ".vionbackup"
        default = "VION-playlist" if playlist else f"VION-backup-{datetime.now():%Y-%m-%d}"
        path, _ = QFileDialog.getSaveFileName(self, self.t(title), default + suffix, f"VION (*{suffix})")
        if path:
            try:
                export_backup(self.library, Path(path if path.endswith(suffix) else path + suffix),
                              source_id=source.id if playlist else None)
            except (OSError, ValueError, DatabaseError):
                self.data_error()
            else:
                self.playlist_page.summary.setText(self.t("Export completed. Authentication data was excluded."))

    def restore_data(self, *, playlist=False):
        if self.tasks:
            self.playlist_page.summary.setText(self.t("Wait for the current updates to finish."))
            return
        label = "Import playlist" if playlist else "Restore backup"
        filters = "Playlists (*.vionplaylist *.json *.m3u *.m3u8)" if playlist else "VION (*.vionbackup)"
        path, _ = QFileDialog.getOpenFileName(self, self.t(label), "", self.t(filters))
        if not path:
            return
        if playlist and Path(path).suffix.lower() in {".json", ".m3u", ".m3u8"}:
            self.edit_playlist()
            page = self.playlist_page
            page.kind.setCurrentIndex(page.kind.findData("local"))
            page.location.setText(path)
            return
        try:
            kind, payload = read_backup(path)
            if (kind == "playlist") != playlist:
                raise ValueError("Wrong backup type")
        except (OSError, ValueError, DatabaseError, KeyError, TypeError, OverflowError, RecursionError):
            self.data_error()
            return
        replace_all = False
        if not playlist:
            prompt = QMessageBox(self)
            prompt.setWindowTitle(self.t(label))
            prompt.setText(self.t("Choose how to restore the backup."))
            merge = prompt.addButton(self.t("Merge with existing data"), QMessageBox.ButtonRole.AcceptRole)
            replace_all_button = prompt.addButton(self.t("Back up and replace all data"), QMessageBox.ButtonRole.DestructiveRole)
            prompt.addButton(self.t("Cancel"), QMessageBox.ButtonRole.RejectRole)
            prompt.exec()
            if prompt.clickedButton() not in (merge, replace_all_button):
                return
            replace_all = prompt.clickedButton() == replace_all_button
        if self.tasks:
            self.playlist_page.summary.setText(self.t("Wait for the current updates to finish."))
            return
        try:
            restore(self.library, payload, replace_all=replace_all)
        except (OSError, ValueError, DatabaseError, KeyError, TypeError, OverflowError, RecursionError):
            self.data_error()
            return
        if replace_all:
            self.stop()
            self.current = self.selected_source = None
            self.restored_preferences = True
        self.reload()
        self.refresh_programme_labels()
        self.playlist_page.summary.setText(self.t("Restore completed. Relaunch VION to apply all settings."))

    def open_data_folder(self, path):
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                raise OSError("Could not open folder")
        except OSError:
            self.data_error()

    def refresh_source(self, source):
        self.submit_source(source.name, source.kind, source.location, source.expected, source.headers, source.id)

    def submit_source(self, name, kind, location, expected, headers, identifier, callback=None):
        if identifier in self.pending_sources:
            return False
        self.pending_sources.add(identifier)
        self.playlist_page.summary.setText(self.t("Updating source…"))
        task = SourceTask(self.library, name, kind, location, identifier, expected, headers)
        key = id(task)
        self.tasks[key] = task

        def finished(new_id, error):
            self.tasks.pop(key, None)
            self.pending_sources.discard(identifier)
            if new_id is not None and self.selected_source is None:
                self.selected_source = new_id
            self.reload()
            self.refresh_programme_labels()
            if callback:
                callback(self.t(error) if error else None)
            self.playlist_page.summary.setText(self.t(error or "Source updated"))

        task.result.complete.connect(finished, Qt.ConnectionType.QueuedConnection)
        self.pool.start(task)
        return True

    def preferences(self):
        dialog = QDialog(self)
        form = QFormLayout(dialog)
        binding = []
        language_labels = {"en": "English", "ko": "한국어", "ja": "日本語"}
        decoder_labels = {AUTO_DECODER: "Automatic", "hardware-only": "Hardware only", "no": "Software only"}
        for label, key, options, current in (
            ("Language", "language", ["en", "ko", "ja"], self.language),
            ("Appearance", "theme", ["Dark", "Light", "System"], self.settings.value("theme", "Dark")),
            ("Decoder", "decoder", [AUTO_DECODER, "hardware-only", "no"], AUTO_DECODER if self.decoder == "videotoolbox" else self.decoder),
            ("Auto-refresh EPG", "auto_epg", ["On", "Off"], "On" if self.settings.value("auto_epg", False, type=bool) else "Off"),
            ("Download channel logos", "logos", ["On", "Off"], "On" if self.settings.value("logos", False, type=bool) else "Off"),
            ("Automatic backups", "backup/automatic", ["On", "Off"], "On" if self.settings.value("backup/automatic", True, type=bool) else "Off"),
            ("Reconnect", "reconnect", ["On", "Off"], "On" if self.settings.value("reconnect", True, type=bool) else "Off"),
        ):
            combo = QComboBox()
            labels = [decoder_labels.get(v, v) if key == "decoder" else v for v in options]
            for value, title in zip(options, labels):
                combo.addItem(language_labels.get(value, self.t(title)), value)
            combo.setCurrentIndex(max(0, combo.findData(current)))
            form.addRow(self.t(label), combo)
            binding.append((label, key, combo, options, labels))
        data = QLabel(str(self.library.path.parent))
        form.addRow(self.t("Data management"), data)
        form.addRow(self.button("Open data folder", lambda: self.open_data_folder(self.library.path.parent)))
        form.addRow(self.button("Open backup folder", lambda: self.open_data_folder(backup_folder(self.library.path))))
        form.addRow(self.button("About VION" if WINDOWS else "About & Updates", lambda: self.about_menu.settings_entry(dialog)))

        def translate_dialog():
            dialog.setWindowTitle(self.t("Settings"))
            form.labelForField(data).setText(self.t("Data management"))
            for label, key, combo, options, labels in binding:
                form.labelForField(combo).setText(self.t(label))
                for row, (value, title) in enumerate(zip(options, labels)):
                    combo.setItemText(row, language_labels.get(value, self.t(title)))
                if key == "decoder":
                    combo.setToolTip(self.t("Software decoding can increase CPU and battery use."))

        def apply_change(key, widget, index):
            if not self.setting(key, widget.itemData(index)):
                widget.blockSignals(True)
                widget.setCurrentIndex(max(0, widget.findData(self.decoder)))
                widget.blockSignals(False)
            elif key == "language":
                translate_dialog()

        for _, key, combo, _, _ in binding:
            combo.currentIndexChanged.connect(lambda i, k=key, w=combo: apply_change(k, w, i))
        translate_dialog()
        dialog.exec()

    def setting(self, key, value):
        if key == "decoder":
            return self.set_decoder(value, persist=True)
        self.settings.setValue(key, value == "On" if key in {"reconnect", "auto_epg", "logos", "backup/automatic"} else value)
        if key == "language":
            self.apply_language(value)
        elif key == "logos":
            self.request_logos()
        elif key == "theme":
            self.apply_theme()
        elif key == "auto_epg" and value == "On":
            self.refresh_due_guides()
        elif key == "reconnect" and value == "Off":
            self.cancel_reconnect()
        return True

    def diagnostics(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.t("Playback diagnostics"))
        dialog.resize(660, 460)
        layout = QVBoxLayout(dialog)
        lines = [f"{self.t('Engine')}: {self.engine.property('mpv-version') or 'libmpv'}",
                 f"FFmpeg: {self.engine.property('ffmpeg-version') or self.t('Unknown')}",
                 f"{self.t('Reconnect attempts')}: {self.retries}"]
        if self.state:
            lines.extend(f"{key}: {value}" for key, value in self.state.items() if value is not None and key != "channel")
            for key in ("video-bitrate", "audio-bitrate", "cache-buffering-state", "decoder-frame-drop-count"):
                if value := self.engine.property(key):
                    lines.append(f"{key}: {value}")
        for key, value in self.engine.ffmpeg_capabilities().items():
            lines.append(f"{self.t(key)}: {value}")
        report = "\n".join(lines)
        view = QPlainTextEdit(report)
        view.setReadOnly(True)
        layout.addWidget(view)
        controls = QHBoxLayout()
        controls.addWidget(self.button("Copy diagnostics", lambda: QApplication.clipboard().setText(report)))
        controls.addWidget(self.button("Export diagnostics", lambda: self.export_diagnostics(dialog, report)))
        controls.addStretch()
        controls.addWidget(self.button("Close", dialog.accept))
        layout.addLayout(controls)
        dialog.exec()

    def export_diagnostics(self, dialog, report):
        path, _ = QFileDialog.getSaveFileName(dialog, self.t("Export diagnostics"), "vion-diagnostics.txt")
        if path:
            try:
                Path(path).write_text(report + "\n", encoding="utf-8")
            except OSError:
                QMessageBox.warning(dialog, self.t("Playback diagnostics"), self.t("Could not save diagnostics."))

    def closeEvent(self, event):
        self.fullscreen_timer.stop()
        QApplication.instance().removeEventFilter(self)
        self.rerun.stop()
        if not self.restored_preferences:
            self.settings.setValue("rail_compact", self.rail_compact)
            if not self.isFullScreen():
                self.settings.setValue("geometry", self.saveGeometry())
                if self.browser.isVisible():
                    self.settings.setValue("channel_width", self.browser.width())
        super().closeEvent(event)
