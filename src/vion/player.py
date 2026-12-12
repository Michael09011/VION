import ctypes as C
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from .mpv import FBO, GLInit, Lookup, Parameter, Pointer, Update, address


class Video(QOpenGLWidget):
    ready = Signal()
    failed = Signal(str)
    repaint_requested = Signal()

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.renderer = Pointer()
        self.last_frame_at = None
        self.repaint_requested.connect(self.update, Qt.ConnectionType.QueuedConnection)
        self.update_callback = Update(lambda _: self.repaint_requested.emit())

    def initializeGL(self):
        context = self.context()
        self.lookup = Lookup(lambda _, name: int(context.getProcAddress(name)))
        init = GLInit(self.lookup, None)
        api = C.create_string_buffer(b"opengl")
        params = (Parameter * 3)(Parameter(1, address(api)), Parameter(2, address(init)))
        lib = self.engine.lib
        try:
            self.engine.check(lib.mpv_render_context_create(
                C.byref(self.renderer), self.engine.handle, params
            ))
        except RuntimeError as error:
            self.failed.emit(str(error))
            return
        context.aboutToBeDestroyed.connect(self.release)
        lib.mpv_render_context_set_update_callback(self.renderer, self.update_callback, None)
        self.ready.emit()

    def paintGL(self):
        if self.renderer:
            # QSize uses the same fractional-scale rounding as Qt's framebuffer.
            physical_size = self.size() * self.devicePixelRatioF()
            fbo = FBO(self.defaultFramebufferObject(), physical_size.width(), physical_size.height(), 0)
            flip = C.c_int(1)
            params = (Parameter * 3)(Parameter(3, address(fbo)), Parameter(4, address(flip)))
            updates = self.engine.lib.mpv_render_context_update(self.renderer)
            result = self.engine.lib.mpv_render_context_render(self.renderer, params)
            if result >= 0 and updates & 1:  # MPV_RENDER_UPDATE_FRAME
                self.last_frame_at = time.monotonic()
            if result < 0:
                self.failed.emit(self.engine.lib.mpv_error_string(result).decode())

    def release(self):
        if self.renderer:
            self.makeCurrent()
            lib = self.engine.lib
            lib.mpv_render_context_set_update_callback(self.renderer, Update(), None)
            lib.mpv_render_context_free(self.renderer)
            self.renderer = Pointer()
            self.last_frame_at = None
            self.doneCurrent()
