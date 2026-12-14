"""Render the existing VION brand as a multi-resolution, PNG-backed Windows ICO."""
import argparse
import struct
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


def make_icon(source: Path, destination: Path) -> None:
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        raise ValueError(f"Invalid icon source: {source}")
    sizes = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
    frames = []
    for side in sizes:
        image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, side, side))
        painter.end()
        payload = QByteArray()
        buffer = QBuffer(payload)
        try:
            if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, "PNG"):
                raise OSError(f"Could not encode the {side}px icon")
        finally:
            buffer.close()
        frames.append(bytes(payload))
    offset = 6 + 16 * len(frames)
    directory = bytearray(struct.pack("<HHH", 0, 1, len(frames)))
    for side, frame in zip(sizes, frames):
        directory += struct.pack("<BBBBHHII", side % 256, side % 256, 0, 0, 1, 32, len(frame), offset)
        offset += len(frame)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(directory + b"".join(frames))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    make_icon(args.source, args.destination)
