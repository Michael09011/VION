"""Qt widget backed by libmpv's software render API (no Win32 OpenGL required)."""
import ctypes as C
import time

from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QWidget

from .mpv import Parameter, Pointer, Update, address


class SoftwareVideo(QWidget):
    ready = Signal()
    failed = Signal(str)
    repaint_requested = Signal()

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.renderer = Pointer()
        self.last_frame_at = None
        self.image = QImage()
        self.storage = None
        self.size_px = (0, 0)
        self.initialized = False
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.repaint_requested.connect(self.update, Qt.ConnectionType.QueuedConnection)
        self.update_callback = Update(lambda _: self.repaint_requested.emit())

    def showEvent(self, event):
        super().showEvent(event)
        if self.initialized:
            return
        self.initialized = True
        api = C.create_string_buffer(b"sw")
        params = (Parameter * 2)(Parameter(1, address(api)))
        try:
            self.engine.check(self.engine.lib.mpv_render_context_create(
                C.byref(self.renderer), self.engine.handle, params
            ))
        except RuntimeError as error:
            self.failed.emit(str(error))
            return
        self.engine.lib.mpv_render_context_set_update_callback(self.renderer, self.update_callback, None)
        self.ready.emit()

    def isValid(self):
        return bool(self.renderer)

    def grabFramebuffer(self):
        return self.image.copy()

    def paintEvent(self, event):
        target = self.size()
        if target.width() > 1920 or target.height() > 1080:
            target = target.scaled(QSize(1920, 1080), Qt.AspectRatioMode.KeepAspectRatio)
        width, height = target.width(), target.height()
        if self.renderer and width > 0 and height > 0:
            stride = (width * 4 + 63) & ~63
            fresh = self.size_px != (width, height)
            if fresh:
                self.image = QImage()
                self.storage = C.create_string_buffer(stride * height + 63)
                aligned = (C.addressof(self.storage) + 63) & ~63
                self.pixels = (C.c_ubyte * (stride * height)).from_address(aligned)
                self.size_px = (width, height)
            updates = self.engine.lib.mpv_render_context_update(self.renderer)
            if fresh or updates & 1:
                dims = (C.c_int * 2)(width, height)
                pitch = C.c_size_t(stride)
                rgb = C.create_string_buffer(b"bgr0")
                params = (Parameter * 5)(
                    Parameter(17, address(dims)), Parameter(18, address(rgb)),
                    Parameter(19, address(pitch)), Parameter(20, C.cast(self.pixels, Pointer)),
                )
                result = self.engine.lib.mpv_render_context_render(self.renderer, params)
                if result < 0:
                    self.failed.emit(self.engine.lib.mpv_error_string(result).decode())
                else:
                    self.image = QImage(memoryview(self.pixels).cast("B"), width, height, stride, QImage.Format.Format_RGB32)
                    if updates & 1:
                        self.last_frame_at = time.monotonic()
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if not self.image.isNull():
            painter.drawImage(self.rect(), self.image)
        painter.end()

    def release(self):
        if self.renderer:
            self.engine.lib.mpv_render_context_set_update_callback(self.renderer, Update(), None)
            self.engine.lib.mpv_render_context_free(self.renderer)
            self.renderer = Pointer()
        self.image = QImage()
        self.storage = None
