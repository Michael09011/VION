"""Playlist management and a single-page source editor."""
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMenu, QMessageBox, QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .playlist import headers


def format_label(source):
    if source.format:
        return source.format.upper() if source.format != "direct" else "URL"
    if source.kind == "direct":
        return "URL"
    suffix = urlsplit(source.location).path.lower().rsplit(".", 1)[-1]
    return "JSON" if suffix == "json" else "M3U" if suffix in {"m3u", "m3u8"} else "AUTO"


def display_location(source):
    if source.kind == "local":
        return source.location
    url = urlsplit(source.location)
    return url._replace(netloc=url.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()


class PlaylistPage(QStackedWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.sources = {}
        self.identifier = None
        self.suggested = ""
        self.overview, layout = self.page()
        layout.addWidget(window.translated_label("Playlist management", "title"))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([window.t(label) for label in (
            "Name", "Type", "Source address", "Channels", "Last refreshed", "Status",
        )])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.playlist_actions)
        self.table.itemDoubleClicked.connect(lambda _: self.edit_selected())
        layout.addWidget(self.table, 1)
        actions = QHBoxLayout()
        for label, callback in (
            ("Add playlist", lambda: self.edit()), ("Edit", self.edit_selected),
            ("Refresh", lambda: self.with_selected(window.refresh_source)),
            ("Move up", lambda: self.with_selected(lambda source: self.move(source, -1))),
            ("Move down", lambda: self.with_selected(lambda source: self.move(source, 1))),
            ("Remove", lambda: self.with_selected(window.remove_source)),
        ):
            actions.addWidget(window.button(label, callback))
        actions.addStretch()
        layout.addLayout(actions)
        transfers = QHBoxLayout()
        for label, callback in (
            ("Full backup", window.export_data), ("Restore backup", window.restore_data),
            ("Export playlist", lambda: self.with_selected(window.export_data)),
            ("Import playlist", lambda: window.restore_data(playlist=True)),
        ):
            transfers.addWidget(window.button(label, callback))
        transfers.addStretch()
        layout.addLayout(transfers)
        self.summary = window.label(name="secondary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.addWidget(self.overview)

        self.editor, layout = self.page()
        self.editor_title = window.label("", "title")
        layout.addWidget(self.editor_title)
        form = self.form = QFormLayout()
        layout.addLayout(form)
        self.name = QLineEdit()
        form.addRow(window.t("Name"), self.name)
        self.kind = QComboBox()
        for label, value in (("Playlist URL", "remote"), ("Local file", "local"), ("Direct stream", "direct")):
            self.kind.addItem(window.t(label), value)
        form.addRow(window.t("Source"), self.kind)
        path_row = self.path_row = QWidget()
        path_layout = QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        self.location = QLineEdit()
        path_layout.addWidget(self.location)
        self.browse = window.button("Browse…", self.pick_file)
        path_layout.addWidget(self.browse)
        form.addRow(window.t("Source address"), path_row)
        self.format = QComboBox()
        for label, value in (("Automatic", "auto"), ("JSON", "json"), ("M3U", "m3u")):
            self.format.addItem(window.t(label), value)
        form.addRow(window.t("Type"), self.format)
        self.header_fields = {}
        self.advanced = QWidget()
        advanced_form = QFormLayout(self.advanced)
        advanced_form.setContentsMargins(0, 0, 0, 0)
        for label in ("User-Agent", "Referer", "Origin"):
            editor = QLineEdit()
            self.header_fields[label] = editor
            advanced_form.addRow(label, editor)
        advanced = QPushButton(window.t("Advanced playback HTTP headers"), checkable=True)
        advanced.setProperty("i18n_text", "Advanced playback HTTP headers")
        advanced.toggled.connect(self.advanced.setVisible)
        layout.addWidget(advanced)
        layout.addWidget(self.advanced)
        self.advanced.hide()
        self.advanced_toggle = advanced
        self.error = window.label(name="stateError")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addWidget(window.button("Cancel", self.open_list))
        buttons.addWidget(window.button("Save playlist", self.save))
        buttons.addStretch()
        layout.addLayout(buttons)
        layout.addStretch()
        self.addWidget(self.editor)
        self.kind.currentIndexChanged.connect(self.kind_changed)
        self.location.textChanged.connect(self.suggest)

    def retranslate(self):
        tr = self.window.t
        self.table.setHorizontalHeaderLabels([tr(label) for label in (
            "Name", "Type", "Source address", "Channels", "Last refreshed", "Status",
        )])
        for field, key in (
            (self.name, "Name"), (self.kind, "Source"),
            (self.path_row, "Source address"), (self.format, "Type"),
        ):
            self.form.labelForField(field).setText(tr(key))
        for combo, labels in (
            (self.kind, ("Playlist URL", "Local file", "Direct stream")),
            (self.format, ("Automatic", "JSON", "M3U")),
        ):
            for index, key in enumerate(labels):
                combo.setItemText(index, tr(key))
        self.editor_title.setText(tr("Edit playlist" if self.identifier is not None else "Add playlist"))
        self.kind_changed()

    def page(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(14, 14, 14, 14)
        return widget, layout

    def selected(self):
        item = self.table.item(self.table.currentRow(), 0)
        return self.sources.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def with_selected(self, callback):
        source = self.selected()
        if source:
            callback(source)

    def playlist_actions(self, point):
        item = self.table.itemAt(point)
        if not item:
            return
        self.table.selectRow(item.row())
        source = self.selected()
        menu = QMenu(self)
        label = "Remove playlist favorite" if source.favorite else "Favorite playlist"
        menu.addAction(self.window.t(label), lambda: self.window.favorite_playlist(source))
        menu.exec(self.table.viewport().mapToGlobal(point))

    def edit_selected(self):
        self.with_selected(self.edit)

    def update_rows(self, sources):
        old = self.selected()
        self.sources = {source.id: source for source in sources}
        self.table.setRowCount(len(sources))
        for index, source in enumerate(sources):
            refreshed = datetime.fromtimestamp(source.updated).strftime("%Y-%m-%d %H:%M") if source.updated else "—"
            status = source.error or (
                self.window.t("{count} skipped").format(count=source.skipped) if source.skipped else self.window.t("Ready")
            )
            for col, text in enumerate((
                (f"★ {source.name}" if source.favorite else source.name), format_label(source), display_location(source),
                str(source.count), refreshed, status,
            )):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                item.setData(Qt.ItemDataRole.UserRole, source.id)
                self.table.setItem(index, col, item)
            if old and source.id == old.id:
                self.table.selectRow(index)
        if not sources:
            self.summary.setText(self.window.t("Import a playlist to add channels."))

    def open_list(self):
        self.setCurrentWidget(self.overview)

    def move(self, source, step):
        self.window.library.move(source.id, step)
        self.window.reload()

    def kind_changed(self):
        kind = self.kind.currentData()
        self.browse.setVisible(kind == "local")
        self.form.setRowVisible(self.format, kind != "direct")
        self.location.setPlaceholderText(self.window.t("Local file") if kind == "local" else "https://")

    def suggest(self, location):
        current = self.name.text()
        if current and current != self.suggested:
            return
        try:
            parsed = urlsplit(location)
            suggested = Path(unquote(parsed.path)).stem or parsed.hostname or ""
        except ValueError:
            suggested = ""
        self.suggested = suggested
        self.name.setText(suggested)

    def pick_file(self):
        chooser = QFileDialog(self, self.window.t("Import IPTV playlist"))
        chooser.setNameFilter(self.window.t("Playlists (*.json *.m3u *.m3u8)"))
        chooser.setFileMode(QFileDialog.FileMode.ExistingFile)
        chooser.setOption(QFileDialog.Option.DontUseNativeDialog)
        if chooser.exec():
            self.location.setText(chooser.selectedFiles()[0])

    def edit(self, source=None, rename=False):
        self.identifier = source.id if source else None
        self.editor_title.setText(self.window.t("Edit playlist" if source else "Add playlist"))
        self.suggested = ""
        self.kind.setCurrentIndex(max(0, self.kind.findData(source.kind if source else "remote")))
        self.format.setCurrentIndex(max(0, self.format.findData(source.expected if source else "auto")))
        self.location.setText(source.location if source else "")
        self.name.setText(source.name if source else "")
        for label, field in self.header_fields.items():
            field.setText(source.headers.get(label, "") if source else "")
        self.advanced_toggle.setChecked(bool(source and source.headers))
        self.error.clear()
        self.kind_changed()
        self.setCurrentWidget(self.editor)
        if rename:
            self.name.selectAll()
            self.name.setFocus()

    def save(self):
        name, location = self.name.text().strip(), self.location.text().strip()
        if not name or not location:
            self.error.setText(self.window.t("Enter a name and source address"))
            return
        try:
            playback_headers = headers({name: field.text() for name, field in self.header_fields.items() if field.text().strip()}, strict=True)
        except ValueError as error:
            self.error.setText(self.window.t(str(error)))
            return
        kind, expected = self.kind.currentData(), self.format.currentData()
        source = self.sources.get(self.identifier)
        if source and (source.kind, source.location, source.expected, source.headers) == (kind, location, expected, playback_headers):
            self.window.library.rename(source.id, name)
            self.window.reload()
            self.open_list()
            return
        self.error.setText(self.window.t("Updating source…"))
        self.editor.setEnabled(False)

        def completed(error):
            self.editor.setEnabled(True)
            if error:
                self.error.setText(error)
            else:
                self.open_list()
                self.summary.setText(self.window.t("Source updated"))

        if not self.window.submit_source(name, kind, location, expected, playback_headers, self.identifier, completed):
            self.editor.setEnabled(True)
            self.error.setText(self.window.t("Playlist update is already in progress"))
