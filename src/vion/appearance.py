"""Desktop palette, media-library row drawing and brand assets."""
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

BRAND_PATH = Path(__file__).with_name("assets") / "brand.svg"

PALETTES = {
    "Dark": ("#0e131c", "#141c28", "#ecf2fc", "#a2b1c7", "#9fc5ff", "#1b2636", "#233247", "#263d61", "#2a394e"),
    "Light": ("#eef3fa", "#f9fbff", "#152840", "#485d79", "#2159a3", "#e4edf8", "#d7e4f4", "#c6ddfc", "#c8d6e8"),
}

THEME = """
QMainWindow, QDialog, QWidget#workspace { background: @base; color: @text; }
QWidget { color: @text; font-size: 13px; }
QFrame#navigation, QFrame#browser, QFrame#programmeCard { background: @panel; }
QFrame#navigation { border-right: 1px solid @line; }
QFrame#browser { border-left: 1px solid @line; }
QWidget#emptyVideo { background: @panel; border: 1px solid @line; border-radius: 10px; }
QLabel#brand { font-size: 20px; font-weight: 700; letter-spacing: 0.06em; }
QLabel#panelTitle { font-size: 18px; font-weight: 650; }
QLabel#title { font-size: 24px; font-weight: 650; }
QLabel#eyebrow { color: @muted; font-size: 11px; font-weight: 600; }
QLabel#status, QLabel#channelCount, QLabel#secondary { color: @muted; }
QLabel#stateError { color: #e08787; }
QLabel#badge, QLabel#liveBadge, QPushButton#decoderBadge { color: @accent; background: @control; border-radius: 4px;
    font-size: 10px; font-weight: 700; padding: 4px 6px; }
QLabel#liveBadge { color: #e18f91; }
QPushButton#decoderBadge:hover { background: @hover; }
QPushButton#decoderBadge:focus { border: 1px solid @accent; }
QPushButton, QComboBox, QLineEdit, QDateEdit { background: @control; border: 1px solid transparent;
    border-radius: 7px; padding: 6px 9px; }
QPushButton:hover, QComboBox:hover { background: @hover; }
QPushButton#rail { background: transparent; text-align: left; padding: 7px 9px; }
QPushButton#rail:hover, QPushButton#quiet:hover { background: @hover; }
QPushButton#rail:checked { background: @selection; color: @text; }
QPushButton#quiet { background: transparent; }
QPushButton#transport { background: transparent; padding: 5px; }
QPushButton#transport:hover { background: @hover; }
QPushButton#primary { background: @selection; padding: 6px 9px; }
QPushButton#primary:hover { background: @hover; }
QPushButton:focus, QLineEdit:focus, QComboBox:focus { border-color: @accent; }
QLineEdit#channelSearch { background: @base; border: 1px solid @line; padding: 7px 8px; }
QLineEdit#channelSearch:focus { border-color: @accent; }
QTableWidget { background: @panel; color: @text; border: 1px solid @line;
    border-radius: 6px; gridline-color: @line; }
QHeaderView::section { background: @control; color: @muted; border: 0;
    border-bottom: 1px solid @line; padding: 6px 5px; }
QTableWidget::item { padding: 4px; }
QTableWidget::item:selected { background: @selection; color: @text; }
QListWidget { border: 0; background: transparent; outline: 0; }
QListWidget#playlistRail::item { padding: 6px 7px; border-radius: 5px; }
QListWidget#playlistRail::item:hover { background: @hover; }
QListWidget::item:selected { background: @selection; }
QComboBox::drop-down, QDateEdit::drop-down { border: 0; width: 20px; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url("@chevron"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: @panel; color: @text; selection-background-color: @selection; }
QSlider::groove:horizontal { background: @line; height: 4px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @accent; border-radius: 2px; }
QSlider::handle:horizontal { background: @text; width: 10px; height: 10px; margin: -3px 0;
    border-radius: 5px; }
QProgressBar { background: @line; border: 0; border-radius: 1px; }
QProgressBar::chunk { background: @accent; border-radius: 1px; }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: @selection; }
"""

PROGRAMME_ROLE = int(Qt.ItemDataRole.UserRole) + 2
FAVORITE_ROLE = PROGRAMME_ROLE + 1
PLAYING_ROLE = PROGRAMME_ROLE + 2


class ChannelDelegate(QStyledItemDelegate):
    favorite_clicked = Signal(int)

    @staticmethod
    def favorite_rect(rect):
        return QRect(rect.right() - 27, rect.top(), 27, rect.height())

    def editorEvent(self, event, model, option, index):
        if (event.type() in {QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                             QEvent.Type.MouseButtonDblClick}
                and event.button() == Qt.MouseButton.LeftButton
                and self.favorite_rect(option.rect).contains(event.position().toPoint())):
            if event.type() == QEvent.Type.MouseButtonRelease:
                self.favorite_clicked.emit(index.data(Qt.ItemDataRole.UserRole))
            return True
        return super().editorEvent(event, model, option, index)

    def __init__(self, parent):
        super().__init__(parent)
        self.colors = PALETTES["Dark"]

    def sizeHint(self, option, index):
        return QSize(0, 46)

    def paint(self, painter, option, index):
        _, _, text, muted, accent, control, hover, selection, line = self.colors
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        row = option.rect.adjusted(1, 2, -1, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.setPen(Qt.PenStyle.NoPen)
        if selected or hovered:
            painter.setBrush(QColor(selection if selected else hover))
            painter.drawRoundedRect(row, 7, 7)
        elif index.data(PLAYING_ROLE):
            painter.setBrush(QColor(control))
            painter.drawRoundedRect(row, 7, 7)
        elif row.height() > 0:
            painter.fillRect(QRect(row.x() + 44, row.bottom(), max(0, row.width() - 51), 1), QColor(line))
        if index.data(PLAYING_ROLE):
            painter.fillRect(QRect(row.x(), row.y() + 5, 2, row.height() - 10), QColor(accent))
        logo = QRect(row.x() + 5, row.center().y() - 15, 30, 30)
        painter.setBrush(QColor(control))
        painter.drawRoundedRect(logo, 6, 6)
        image = index.data(Qt.ItemDataRole.DecorationRole)
        name = index.data(Qt.ItemDataRole.DisplayRole) or ""
        if isinstance(image, QIcon) and not image.isNull():
            image.paint(painter, logo.adjusted(3, 3, -3, -3))
        else:
            painter.setPen(QColor(accent))
            painter.drawText(logo, Qt.AlignmentFlag.AlignCenter, name[:2].upper())
        favorite = index.data(FAVORITE_ROLE)
        if favorite or hovered:
            painter.setPen(QColor(accent if favorite else muted))
            painter.drawText(self.favorite_rect(option.rect), Qt.AlignmentFlag.AlignCenter, "★" if favorite else "☆")
        label = QRect(row.x() + 44, row.y() + 2, max(0, row.width() - 75), 20)
        font = QFont(option.font)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(text))
        painter.drawText(label, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideRight, label.width()))
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(muted))
        label.translate(0, 20)
        subtitle = index.data(PROGRAMME_ROLE) or ""
        painter.drawText(label, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
            subtitle, Qt.TextElideMode.ElideRight, label.width()))
        painter.restore()


def apply_palette(widget, theme):
    colors = PALETTES.get(theme, PALETTES["Dark"])
    arrow = BRAND_PATH.with_name(f"chevron-{theme.lower()}.svg")
    style = THEME.replace("@chevron", arrow.as_posix())
    for token, color in zip(
        ("base", "panel", "text", "muted", "accent", "control", "hover", "selection", "line"),
        colors,
    ):
        style = style.replace("@" + token, color)
    palette = widget.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(colors[0]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(colors[2]))
    palette.setColor(QPalette.ColorRole.Base, QColor(colors[1]))
    palette.setColor(QPalette.ColorRole.Text, QColor(colors[2]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(colors[7]))
    widget.setPalette(palette)
    widget.setStyleSheet(style)
    return colors
