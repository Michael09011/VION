"""Rasterize the VION identity into an Apple iconset."""
import argparse
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
parser.add_argument("destination", type=Path)
args = parser.parse_args()
args.destination.mkdir(parents=True, exist_ok=True)
renderer = QSvgRenderer(str(args.source))
if not renderer.isValid():
    raise SystemExit("Cannot read the VION SVG")
for logical in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        side = logical * scale
        image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, side, side))
        painter.end()
        suffix = "@2x" if scale == 2 else ""
        if not image.save(str(args.destination / f"icon_{logical}x{logical}{suffix}.png")):
            raise SystemExit("Cannot write the VION iconset")
