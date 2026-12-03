"""Virtualised, scrollable XMLTV timeline with fixed time and channel headers."""
from datetime import datetime

from PySide6.QtCore import QRect, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QAbstractScrollArea

CHANNEL_WIDTH = 158
ROW_HEIGHT = 49
HEADER_HEIGHT = 38
HOUR_WIDTH = 166


class Timeline(QAbstractScrollArea):
    programme_selected = Signal(object, object, object)
    channel_activated = Signal(int)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.rows = []
        self.start = self.stop = 0
        self.selected = (-1, -1)
        self.hit_boxes = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(window.t("Programme guide"))
        self.viewport().setMouseTracking(True)
        self.horizontalScrollBar().valueChanged.connect(lambda _: self.viewport().update())
        self.verticalScrollBar().valueChanged.connect(lambda _: self.viewport().update())
        self.clock = QTimer(self, interval=60_000)
        self.clock.timeout.connect(self.viewport().update)
        self.clock.start()

    def load(self, rows, start, stop, *, scroll_to_now=False):
        self.rows, self.start, self.stop = rows, start, stop
        self.selected = (-1, -1)
        self.update_ranges()
        if scroll_to_now:
            offset = self.position(int(datetime.now().timestamp())) - HOUR_WIDTH
            self.horizontalScrollBar().setValue(max(0, offset))
        self.viewport().update()

    def position(self, stamp):
        return round((stamp - self.start) * HOUR_WIDTH / 3600)

    def update_ranges(self):
        for bar, content, available, step in (
            (self.horizontalScrollBar(), self.position(self.stop), self.viewport().width() - CHANNEL_WIDTH, HOUR_WIDTH // 2),
            (self.verticalScrollBar(), len(self.rows) * ROW_HEIGHT, self.viewport().height() - HEADER_HEIGHT, ROW_HEIGHT),
        ):
            bar.setPageStep(max(1, available))
            bar.setSingleStep(step)
            bar.setRange(0, max(0, content - available))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_ranges()

    def paintEvent(self, event):
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        base, panel, text, muted, accent, control, hover, selection, line = map(QColor, self.window.ui_colors)
        area = self.viewport().rect()
        painter.fillRect(area, base)
        self.hit_boxes = []
        if not self.rows:
            painter.setPen(muted)
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self.window.t("No programme information"))
            return
        x_offset = self.horizontalScrollBar().value()
        y_offset = self.verticalScrollBar().value()
        grid = QRect(CHANNEL_WIDTH, HEADER_HEIGHT, area.width() - CHANNEL_WIDTH, area.height() - HEADER_HEIGHT)
        painter.save()
        painter.setClipRect(grid)
        current = int(datetime.now().timestamp())
        bottom = min(len(self.rows), (y_offset + grid.height()) // ROW_HEIGHT + 1)
        for index in range(y_offset // ROW_HEIGHT, bottom):
            entry, programmes, reason, source, station = self.rows[index]
            y = HEADER_HEIGHT + index * ROW_HEIGHT - y_offset
            painter.fillRect(QRect(grid.left(), y + ROW_HEIGHT - 1, grid.width(), 1), line)
            for programme_index, programme in enumerate(programmes):
                left = CHANNEL_WIDTH + self.position(max(programme.start, self.start)) - x_offset
                right = CHANNEL_WIDTH + self.position(min(programme.stop, self.stop)) - x_offset
                card = QRect(left + 1, y + 3, max(1, right - left - 2), ROW_HEIGHT - 7)
                visible = card.intersected(grid)
                if visible.isEmpty():
                    continue
                playing = programme.start <= current < programme.stop
                chosen = self.selected == (index, programme_index)
                painter.setPen(accent if chosen else Qt.PenStyle.NoPen)
                painter.setBrush(selection if playing or chosen else control)
                painter.drawRoundedRect(card, 6, 6)
                label = card.adjusted(8, 0, -6, 0).intersected(grid)
                painter.setPen(text)
                painter.drawText(label, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                    programme.title, Qt.TextElideMode.ElideRight, max(0, label.width())))
                self.hit_boxes.append((visible, index, programme_index))
        if self.start <= current < self.stop:
            now_x = CHANNEL_WIDTH + self.position(current) - x_offset
            painter.setPen(accent)
            painter.drawLine(now_x, HEADER_HEIGHT, now_x, area.bottom())
        painter.restore()

        painter.fillRect(QRect(0, 0, CHANNEL_WIDTH, area.height()), panel)
        for index in range(y_offset // ROW_HEIGHT, bottom):
            entry, programmes, reason, source, station = self.rows[index]
            y = HEADER_HEIGHT + index * ROW_HEIGHT - y_offset
            label = QRect(10, y, CHANNEL_WIDTH - 20, ROW_HEIGHT)
            painter.setPen(text if programmes else muted)
            painter.drawText(label, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                entry.channel.name, Qt.TextElideMode.ElideRight, label.width()))
        painter.fillRect(QRect(0, 0, area.width(), HEADER_HEIGHT), panel)
        painter.setPen(muted)
        for stamp in range(self.start, self.stop, 1800):
            x = CHANNEL_WIDTH + self.position(stamp) - x_offset
            if CHANNEL_WIDTH <= x < area.width():
                painter.drawText(x + 5, 24, datetime.fromtimestamp(stamp).strftime("%H:%M"))
        painter.drawText(10, 24, self.window.t("Channel"))

    def choose(self, row, column):
        self.selected = row, column
        entry, programmes, reason, source, station = self.rows[row]
        programme = programmes[column] if column >= 0 else None
        self.programme_selected.emit(entry, programme, (reason, source, station))
        self.viewport().update()

    def mousePressEvent(self, event):
        point = event.position().toPoint()
        for rect, row, column in reversed(self.hit_boxes):
            if rect.contains(point):
                self.choose(row, column)
                return
        row = (point.y() - HEADER_HEIGHT + self.verticalScrollBar().value()) // ROW_HEIGHT
        if point.y() >= HEADER_HEIGHT and 0 <= row < len(self.rows):
            self.choose(row, -1)

    def mouseDoubleClickEvent(self, event):
        row, _ = self.selected
        if row >= 0:
            self.channel_activated.emit(self.rows[row][0].id)

    def keyPressEvent(self, event):
        row, column = self.selected
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and row >= 0:
            self.channel_activated.emit(self.rows[row][0].id)
            return
        if not self.rows or key not in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right):
            super().keyPressEvent(event)
            return
        row = max(0, min(len(self.rows) - 1, row + (key == Qt.Key.Key_Down) - (key == Qt.Key.Key_Up)))
        programmes = self.rows[row][1]
        column = max(-1, min(len(programmes) - 1, column + (key == Qt.Key.Key_Right) - (key == Qt.Key.Key_Left)))
        self.choose(row, column)
        self.verticalScrollBar().setValue(row * ROW_HEIGHT)
        if column >= 0:
            self.horizontalScrollBar().setValue(self.position(programmes[column].start))
