"""Stroke icons rendered at device-independent size."""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "add": "M12 5v14 M5 12h14",
    "settings": "M4 6h16 M4 12h16 M4 18h16 M8 4v4 M15 10v4 M10 16v4",
    "diagnostics": "M3 12h4l3-6 4 12 3-6h4",
    "sidebar": "M3 5h18v14H3z M9 5v14",
    "panel": "M3 5h18v14H3z M15 5v14",
    "search": "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0z M15 15l5 5",
    "signal": "M5 15v4 M10 12v7 M15 8v11 M20 4v15",
    "home": "M3 10l9-7 9 7v10H3z M9 20v-6h6v6",
    "channels": "M3 5h18v13H3z M9 22h6",
    "favorite": "m12 3 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z",
    "recent": "M3 12a9 9 0 1 0 3-7 M3 4v8h7 M12 7v5l3 2",
    "guide": "M3 5h18v15H3z M3 10h18 M8 3v4 M16 3v4",
    "sources": "M3 7h18v13H3z M7 7V4h10v3 M8 14h8",
    "previous": "M15 5l-7 7 7 7",
    "next": "M9 5l7 7-7 7",
    "pause": "M5 5l9 7-9 7z M18 5v14",
    "stop": "M6 6h12v12H6z",
    "volume": "M4 9h4l5-4v14l-5-4H4z M17 9c2 1 2 5 0 6",
    "full": "M8 4H4v4 M16 4h4v4 M4 16v4h4 M20 16v4h-4",
}


def icon(name, color):
    markup = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="none" stroke="{color}" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    renderer = QSvgRenderer(QByteArray(markup.encode("ascii")))
    pixmap = QPixmap(36, 36)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, 18, 18))
    painter.end()
    return QIcon(pixmap)
