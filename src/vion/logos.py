"""Small asynchronous disk cache for channel logos."""
from hashlib import sha256
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QObject, QRunnable, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImageReader, QPixmap

from .library import is_web_url, read_limited


class LogoTask(QRunnable):
    def __init__(self, owner, url):
        super().__init__()
        self.owner, self.url = owner, url

    def run(self):
        image = None
        try:
            raw, _ = read_limited(self.url, 512_000, remote=True)
            buffer = QBuffer()
            buffer.setData(QByteArray(raw))
            buffer.open(QBuffer.OpenModeFlag.ReadOnly)
            reader = QImageReader(buffer)
            size = reader.size()
            if size.isValid() and max(size.width(), size.height()) <= 2048:
                reader.setScaledSize(size.scaled(QSize(96, 96), Qt.AspectRatioMode.KeepAspectRatio))
                decoded = reader.read()
                if not decoded.isNull():
                    image = decoded
        except Exception:
            pass
        self.owner.completed.emit(self.url, image)


class Logos(QObject):
    completed = Signal(str, object)
    available = Signal(str, object)

    def __init__(self, directory, pool, parent):
        super().__init__(parent)
        self.directory = Path(directory)
        self.pool = pool
        self.pending = set()
        self.failed = set()
        self.completed.connect(self.finish, Qt.ConnectionType.QueuedConnection)

    def path(self, url):
        return self.directory / (sha256(url.encode()).hexdigest() + ".png")

    def icon(self, url):
        if not is_web_url(url):
            return QIcon()
        path = self.path(url)
        if path.is_file():
            return QIcon(str(path))
        return QIcon()

    def request(self, url):
        if (len(self.pending) < 6 and is_web_url(url) and url not in self.pending
            and url not in self.failed and not self.path(url).is_file()):
            self.pending.add(url)
            self.pool.start(LogoTask(self, url))

    def finish(self, url, image):
        self.pending.discard(url)
        if image is None:
            self.failed.add(url)
            self.available.emit(url, QIcon())
        else:
            try:
                self.directory.mkdir(parents=True, exist_ok=True)
                if image.save(str(self.path(url)), "PNG"):
                    files = sorted(self.directory.glob("*.png"), key=lambda path: path.stat().st_mtime)
                    for path in files[:-500]:
                        path.unlink(missing_ok=True)
            except OSError:
                pass
            self.available.emit(url, QIcon(QPixmap.fromImage(image)))
