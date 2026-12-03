"""Desktop programme guide and XMLTV source management."""
from datetime import datetime, time, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QRunnable, Qt
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox, QVBoxLayout,
)

from .desktop import Result


class GuideTask(QRunnable):
    def __init__(self, guide, fields):
        super().__init__()
        self.guide = guide
        self.fields = fields
        self.result = Result()

    def run(self):
        try:
            source = self.guide.save(*self.fields)
            self.result.complete.emit(source, None)
        except Exception as error:
            self.result.complete.emit(None, f"EPG update failed ({type(error).__name__})")


def open_guide(window):
    dialog = QDialog(window)
    dialog.setWindowTitle(window.t("Programme guide"))
    dialog.resize(590, 470)
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    layout.addLayout(form)
    channels = QComboBox()
    for entry in sorted(window.entries, key=lambda row: row.channel.name.casefold()):
        channels.addItem(entry.channel.name, entry)
        if entry.id == window.current:
            channels.setCurrentIndex(channels.count() - 1)
    form.addRow(window.t("Channel"), channels)
    day = QDateEdit(QDate.currentDate(), calendarPopup=True)
    form.addRow(window.t("Date"), day)
    matching = QLabel()
    form.addRow(window.t("Mapping"), matching)
    rows = QListWidget()
    layout.addWidget(rows, 1)
    description = QLabel()
    description.setTextFormat(Qt.TextFormat.PlainText)
    description.setWordWrap(True)
    layout.addWidget(description)
    toolbar = QHBoxLayout()
    layout.addLayout(toolbar)

    def display():
        description.clear()
        rows.clear()
        entry = channels.currentData()
        if entry is None:
            matching.setText("Add IPTV channels to browse the guide")
            return
        source, station, reason = window.guide.resolve(entry)
        matching.setText(reason)
        start_date = day.date().toPython()
        start = int(datetime.combine(start_date, time()).timestamp())
        stop = int(datetime.combine(start_date + timedelta(days=1), time()).timestamp())
        schedule = window.guide.schedule(source, station, start, stop) if station else []
        for row in schedule:
            clock = "–".join(datetime.fromtimestamp(value).strftime("%H:%M") for value in (row.start, row.stop))
            item = QListWidgetItem(f"{clock}   {row.title}", rows)
            item.setData(Qt.ItemDataRole.UserRole, row.description)
        if not schedule:
            description.setText(window.t("No programme information"))

    def mapping():
        entry = channels.currentData()
        if entry is None:
            return
        sources = window.guide.sources()
        choices = ["Automatic"] + [f"{name} ({identifier})" for identifier, name, *_ in sources]
        choice, ok = QInputDialog.getItem(dialog, "Guide mapping", "EPG source", choices, editable=False)
        if not ok:
            return
        if choice == choices[0]:
            window.guide.set_mapping(entry.id)
        else:
            source = sources[choices.index(choice) - 1][0]
            stations = window.guide.stations(source)
            ordered = sorted(stations, key=lambda station: (stations[station], station))
            labels = [f"{', '.join(stations[station])} [{station}]" for station in ordered]
            station, ok = QInputDialog.getItem(dialog, "Guide mapping", "XMLTV channel", labels, editable=False)
            if not ok:
                return
            window.guide.set_mapping(entry.id, source, ordered[labels.index(station)])
        window.update_programme()
        display()

    channels.currentIndexChanged.connect(display)
    day.dateChanged.connect(display)
    rows.currentItemChanged.connect(lambda item, _: description.setText(
        (item.data(Qt.ItemDataRole.UserRole) or "No description") if item else ""
    ))
    toolbar.addWidget(window.button("Map channel", mapping))
    toolbar.addWidget(window.button(window.t("EPG sources"), lambda: (edit_sources(window, dialog), display())))
    toolbar.addStretch()
    display()
    dialog.exec()


def edit_sources(window, parent):
    dialog = QDialog(parent)
    dialog.setWindowTitle(window.t("EPG sources"))
    dialog.resize(570, 320)
    layout = QVBoxLayout(dialog)
    listing = QListWidget()
    layout.addWidget(listing)
    status = QLabel()
    layout.addWidget(status)
    buttons = QHBoxLayout()
    layout.addLayout(buttons)

    def display():
        listing.clear()
        for row in window.guide.sources():
            item = QListWidgetItem(f"{row[4]}   {row[1]}", listing)
            item.setData(Qt.ItemDataRole.UserRole, row)

    def selected():
        item = listing.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def edit(remote=None):
        row = selected() if remote is None else None
        if row is None and remote is None:
            return
        identifier, name, location, remote, priority, _ = row or (None, "", "", remote, 10, None)
        if remote:
            location, ok = QInputDialog.getText(dialog, "XMLTV URL", "HTTP or HTTPS URL", text=location)
        else:
            location, _ = QFileDialog.getOpenFileName(dialog, "Import XMLTV", location, "XMLTV (*.xml *.gz)")
            ok = bool(location)
            name = name or Path(location).stem
        if not ok or not location.strip():
            return
        name, ok = QInputDialog.getText(dialog, "EPG name", "Name", text=name)
        if not ok or not name.strip():
            return
        priority, ok = QInputDialog.getInt(dialog, "EPG priority", "Lower numbers are preferred", priority, 0, 999)
        if ok:
            submit((name.strip(), location.strip(), remote, priority, identifier))

    def submit(fields):
        dialog.setEnabled(False)
        status.setText("Updating programme data…")
        task = GuideTask(window.guide, fields)
        key = id(task)
        window.tasks[key] = task

        def finished(_, error):
            window.tasks.pop(key, None)
            dialog.setEnabled(True)
            status.setText(error or "Programme data updated")
            display()
            window.update_programme()

        task.result.complete.connect(finished, Qt.ConnectionType.QueuedConnection)
        window.pool.start(task)

    def refresh():
        if row := selected():
            submit((*row[1:5], row[0]))

    def remove():
        if (row := selected()) and QMessageBox.question(
            dialog, "Remove EPG source", "Remove the source and its cached schedules?"
        ) == QMessageBox.StandardButton.Yes:
            window.guide.remove(row[0])
            display()
            window.update_programme()

    def add_japan():
        url = "https://epg.pw/xmltv/epg_JP.xml.gz"
        if any(row[2] == url for row in window.guide.sources()):
            status.setText("Japan XMLTV is already registered")
        else:
            submit(("Japan XMLTV", url, True, 10, None))

    layout.addWidget(window.button("Add Japan XMLTV (epg.pw)", add_japan))
    for label, action in [
        ("Import XMLTV", lambda: edit(False)), ("Add URL", lambda: edit(True)),
        ("Edit", edit), ("Refresh", refresh), ("Remove", remove),
    ]:
        buttons.addWidget(window.button(label, action))
    display()
    dialog.exec()
