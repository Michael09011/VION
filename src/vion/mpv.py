"""Minimal libmpv client and OpenGL Render API binding."""
import ctypes as C
import sys
from pathlib import Path

Pointer = C.c_void_p
Update = C.CFUNCTYPE(None, Pointer)
Lookup = C.CFUNCTYPE(Pointer, Pointer, C.c_char_p)


class Parameter(C.Structure):
    _fields_ = [("type", C.c_int), ("data", Pointer)]


class GLInit(C.Structure):
    _fields_ = [("lookup", Lookup), ("context", Pointer)]


class FBO(C.Structure):
    _fields_ = [(name, C.c_int) for name in ("id", "width", "height", "format")]


class Event(C.Structure):
    _fields_ = [
        ("id", C.c_int), ("error", C.c_int), ("reply", C.c_uint64),
        ("data", Pointer),
    ]


class LogMessage(C.Structure):
    _fields_ = [(name, C.c_char_p) for name in ("prefix", "level", "text")]


class EndFile(C.Structure):
    _fields_ = [("reason", C.c_int), ("error", C.c_int)]


def address(value):
    return C.cast(C.pointer(value), Pointer)


class Engine:
    def __init__(self, decoder):
        if getattr(sys, "frozen", False):
            library = Path(sys._MEIPASS) / "mpv" / "libmpv.2.dylib"
        else:
            library = Path("/opt/homebrew/opt/mpv/lib/libmpv.dylib")
        self.lib = C.CDLL(str(library))
        signatures = {
            "create": (Pointer,),
            "initialize": (C.c_int, Pointer),
            "set_option_string": (C.c_int, Pointer, C.c_char_p, C.c_char_p),
            "command_async": (C.c_int, Pointer, C.c_uint64, C.POINTER(C.c_char_p)),
            "get_property_string": (Pointer, Pointer, C.c_char_p),
            "free": (None, Pointer),
            "error_string": (C.c_char_p, C.c_int),
            "request_log_messages": (C.c_int, Pointer, C.c_char_p),
            "wait_event": (C.POINTER(Event), Pointer, C.c_double),
            "terminate_destroy": (None, Pointer),
            "render_context_create": (C.c_int, C.POINTER(Pointer), Pointer, C.POINTER(Parameter)),
            "render_context_set_update_callback": (None, Pointer, Update, Pointer),
            "render_context_render": (C.c_int, Pointer, C.POINTER(Parameter)),
            "render_context_free": (None, Pointer),
        }
        for name, (result, *args) in signatures.items():
            function = getattr(self.lib, "mpv_" + name)
            function.restype = result
            function.argtypes = args
        self.handle = self.lib.mpv_create()
        if not self.handle:
            raise RuntimeError("libmpv initialization failed")
        try:
            for key, value in {
                "config": "no", "load-scripts": "no", "autoload-files": "no",
                "ytdl": "no", "vo": "libmpv", "hwdec": decoder,
                "tls-verify": "yes", "network-timeout": "10", "terminal": "no",
                "load-stats-overlay": "no", "load-osd-console": "no",
            }.items():
                self.check(self.lib.mpv_set_option_string(self.handle, key.encode(), value.encode()))
            self.check(self.lib.mpv_initialize(self.handle))
        except BaseException:
            self.close()
            raise

    def check(self, code):
        if code < 0:
            raise RuntimeError(self.lib.mpv_error_string(code).decode())

    def command(self, *args):
        argv = (C.c_char_p * (len(args) + 1))(*(arg.encode() for arg in args))
        self.check(self.lib.mpv_command_async(self.handle, 0, argv))

    def property(self, name):
        pointer = self.lib.mpv_get_property_string(self.handle, name.encode())
        if pointer:
            try:
                return C.string_at(pointer).decode(errors="replace")
            finally:
                self.lib.mpv_free(pointer)
        return None

    def observe_decoder_log(self):
        self.check(self.lib.mpv_request_log_messages(self.handle, b"v"))

    def events(self):
        while True:
            event = self.lib.mpv_wait_event(self.handle, 0).contents
            if event.id == 0:
                break
            if event.id == 2:
                log = C.cast(event.data, C.POINTER(LogMessage)).contents
                text = (log.text or b"").lower()
                if b"falling back to software decoding" in text:
                    yield "software_fallback", True
                elif b"videotoolbox" in text and (b"fail" in text or b"error" in text):
                    yield "hardware_decode_error", True
            elif event.id == 8:
                yield "file_loaded", None
            elif event.id == 21:
                yield "playback_restart", None
            elif event.id == 7:
                data = C.cast(event.data, C.POINTER(EndFile)).contents
                if data.reason == 4:
                    yield "error", self.lib.mpv_error_string(data.error).decode()

    def close(self):
        if self.handle:
            self.lib.mpv_terminate_destroy(self.handle)
            self.handle = None
