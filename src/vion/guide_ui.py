"""Desktop programme guide and XMLTV source management."""
from datetime import datetime, time, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QRunnable, QTimer, Qt
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox, QVBoxLayout,
)

from .desktop import Result
from .timeline import Timeline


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
            self.result.complete.emit(None, ("EPG update failed", type(error).__name__))


class TimelineTask(QRunnable):
    def __init__(self, guide, entries, start, stop):
        super().__init__()
        self.guide, self.entries, self.start, self.stop = guide, entries, start, stop
        self.result = Result()

    def run(self):
        try:
            self.result.complete.emit(self.guide.timeline(self.entries, self.start, self.stop), None)
        except Exception as error:
            self.result.complete.emit(None, type(error).__name__)


def open_guide(window):
    dialog = QDialog(window)
    dialog.setWindowTitle(window.t("Programme guide"))
    dialog.resize(1000, 630)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 14, 16, 14)
    toolbar = QHBoxLayout()
    layout.addLayout(toolbar)
    toolbar.addWidget(window.label(window.t("Programme guide"), "panelTitle"))
    toolbar.addSpacing(8)
    day = QDateEdit(QDate.currentDate(), calendarPopup=True)
    day.setDisplayFormat("yyyy-MM-dd")
    toolbar.addWidget(day)
    toolbar.addWidget(window.button("Today", lambda: day.setDate(QDate.currentDate())))
    toolbar.addStretch()
    canvas = Timeline(window)
    layout.addWidget(canvas, 1)
    form = QFormLayout()
    form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    layout.addLayout(form)
    channels = QComboBox()
    entries = sorted(window.entries, key=lambda row: row.channel.name.casefold())
    for entry in entries:
        channels.addItem(entry.channel.name, entry)
        if entry.id == window.current:
            channels.setCurrentIndex(channels.count() - 1)
    form.addRow(window.t("Channel"), channels)
    matching = QLabel()
    matching.setTextFormat(Qt.TextFormat.PlainText)
    form.addRow(window.t("Mapping"), matching)
    description = QLabel()
    description.setTextFormat(Qt.TextFormat.PlainText)
    description.setWordWrap(True)
    description.setMaximumHeight(72)
    layout.addWidget(description)
    generation = 0

    def details(entry, programme, diagnostic):
        reason, source, station = diagnostic
        matching.setText("  ·  ".join(filter(None, (window.t(reason), source, station))))
        if programme:
            clock = "–".join(datetime.fromtimestamp(value).strftime("%H:%M") for value in (programme.start, programme.stop))
            description.setText(f"{clock}    {programme.title}\n{programme.description or window.t('No description')}")
        elif entry:
            description.clear()

    def channel_selected():
        item = channels.currentData()
        if item:
            for index, row in enumerate(canvas.rows):
                if row[0].id == item.id:
                    canvas.verticalScrollBar().setValue(index * 49)
                    details(item, None, row[2:])
                    return

    def display():
        nonlocal generation
        generation += 1
        expected = generation
        start_date = day.date().toPython()
        start = int(datetime.combine(start_date, time()).timestamp())
        stop = int(datetime.combine(start_date + timedelta(days=1), time()).timestamp())
        task = TimelineTask(window.guide, entries, start, stop)
        key = id(task)
        window.tasks[key] = task
        description.setText(window.t("Loading programme guide…"))

        def completed(rows, error):
            window.tasks.pop(key, None)
            if generation != expected or not dialog.isVisible():
                return
            description.setText(window.t("Unable to load programme guide") if error else "")
            canvas.load(rows or [], start, stop, scroll_to_now=day.date() == QDate.currentDate())
            channel_selected()

        task.result.complete.connect(completed, Qt.ConnectionType.QueuedConnection)
        window.pool.start(task)

    def mapping():
        entry = channels.currentData()
        if entry is None:
            return
        sources = window.guide.sources()
        choices = [window.t("Automatic")] + [f"{name} ({identifier})" for identifier, name, *_ in sources]
        choice, ok = QInputDialog.getItem(dialog, window.t("Guide mapping"), window.t("EPG source"), choices, editable=False)
        if not ok:
            return
        if choice == choices[0]:
            window.guide.set_mapping(entry.id)
        else:
            source = sources[choices.index(choice) - 1][0]
            stations = window.guide.stations(source)
            ordered = sorted(stations, key=lambda station: (stations[station], station))
            labels = [f"{', '.join(stations[station])} [{station}]" for station in ordered]
            station, ok = QInputDialog.getItem(dialog, window.t("Guide mapping"), window.t("XMLTV channel"), labels, editable=False)
            if not ok:
                return
            window.guide.set_mapping(entry.id, source, ordered[labels.index(station)])
        window.update_programme()
        display()

    def select(entry, programme, diagnostic):
        for index in range(channels.count()):
            if channels.itemData(index).id == entry.id:
                channels.blockSignals(True)
                channels.setCurrentIndex(index)
                channels.blockSignals(False)
                break
        details(entry, programme, diagnostic)

    channels.currentIndexChanged.connect(channel_selected)
    day.dateChanged.connect(display)
    canvas.programme_selected.connect(select)
    canvas.channel_activated.connect(lambda identifier: (window.activate(identifier), dialog.accept()))
    toolbar.addWidget(window.button("Map channel", mapping))
    toolbar.addWidget(window.button("EPG sources", lambda: (edit_sources(window, dialog), display())))
    QTimer.singleShot(0, display)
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
        summaries = window.guide.source_stats()
        for row in window.guide.sources():
            item = QListWidgetItem(f"{row[4]}   {row[1]}", listing)
            item.setData(Qt.ItemDataRole.UserRole, row)
            channels, programmes = summaries.get(row[0], (0, 0))
            item.setToolTip(window.t("{channels} mapped channels · {programmes} programmes · Updated {time}").format(
                channels=channels, programmes=programmes,
                time=datetime.fromtimestamp(row[5]).strftime("%Y-%m-%d %H:%M"),
            ))
        if not listing.count():
            status.setText(window.t("No EPG sources configured"))

    def selected():
        item = listing.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def edit(remote=None):
        row = selected() if remote is None else None
        if row is None and remote is None:
            return
        identifier, name, location, remote, priority, _ = row or (None, "", "", remote, 10, None)
        if remote:
            location, ok = QInputDialog.getText(dialog, window.t("XMLTV URL"), window.t("HTTP or HTTPS URL"), text=location)
        else:
            location, _ = QFileDialog.getOpenFileName(dialog, window.t("Import XMLTV"), location, window.t("XMLTV (*.xml *.gz)"))
            ok = bool(location)
            name = name or Path(location).stem
        if not ok or not location.strip():
            return
        name, ok = QInputDialog.getText(dialog, window.t("EPG name"), window.t("Name"), text=name)
        if not ok or not name.strip():
            return
        priority, ok = QInputDialog.getInt(dialog, window.t("EPG priority"), window.t("Lower numbers are preferred"), priority, 0, 999)
        if ok:
            submit((name.strip(), location.strip(), remote, priority, identifier))

    def submit(fields):
        dialog.setEnabled(False)
        status.setText(window.t("Updating programme data…"))
        task = GuideTask(window.guide, fields)
        key = id(task)
        window.tasks[key] = task

        def finished(_, error):
            window.tasks.pop(key, None)
            dialog.setEnabled(True)
            status.setText(window.error_text(error, "Programme data updated"))
            display()
            window.update_programme()

        task.result.complete.connect(finished, Qt.ConnectionType.QueuedConnection)
        window.pool.start(task)

    def refresh():
        if row := selected():
            submit((*row[1:5], row[0]))

    def remove():
        if (row := selected()) and QMessageBox.question(
            dialog, window.t("Remove EPG source"), window.t("Remove the source and its cached schedules?")
        ) == QMessageBox.StandardButton.Yes:
            window.guide.remove(row[0])
            display()
            window.update_programme()

    def add_japan():
        url = "https://epg.pw/xmltv/epg_JP.xml.gz"
        if any(row[2] == url for row in window.guide.sources()):
            status.setText(window.t("Japan XMLTV is already registered"))
        else:
            submit(("Japan XMLTV", url, True, 10, None))

    layout.addWidget(window.button("Add Japan XMLTV (epg.pw)", add_japan))
    for label, action in [
        (window.t("Import XMLTV"), lambda: edit(False)), ("Add URL", lambda: edit(True)),
        ("Edit", edit), ("Refresh", refresh), ("Remove", remove),
    ]:
        buttons.addWidget(window.button(label, action))
    listing.currentItemChanged.connect(lambda item, _: status.setText(item.toolTip()) if item else None)
    display()
    dialog.exec()
