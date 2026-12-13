"""Minimal libmpv client and OpenGL Render API binding."""
import ctypes as C
import locale
import os
import re
import sys
import time
from pathlib import Path

from .playback_health import retry_after_seconds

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


class Node(C.Structure):
    pass


class NodeList(C.Structure):
    _fields_ = [("count", C.c_int), ("values", C.POINTER(Node)), ("keys", C.POINTER(C.c_char_p))]


class NodeValue(C.Union):
    _fields_ = [("string", C.c_char_p), ("integer", C.c_int64), ("items", C.POINTER(NodeList))]


Node._fields_ = [("value", NodeValue), ("format", C.c_int)]


def string_node(value):
    return Node(NodeValue(string=value.encode()), 1)


class EndFile(C.Structure):
    _fields_ = [("reason", C.c_int), ("error", C.c_int)]


def address(value):
    return C.cast(C.pointer(value), Pointer)


WINDOWS = sys.platform == "win32"
AUTO_DECODER = "d3d11va-copy" if WINDOWS else "videotoolbox-copy"
DECODER_FAMILY = "d3d11va" if WINDOWS else "videotoolbox"
DECODERS = (AUTO_DECODER, "no", "hardware-only") if WINDOWS else (
    "videotoolbox-copy", "videotoolbox", "no", "hardware-only",
)


class Engine:
    def __init__(self, decoder):
        if WINDOWS:
            from .windows_runtime import installed_runtime

            configured = os.environ.get("VION_LIBMPV")
            library = Path(configured) if configured else installed_runtime()
            if library is None:
                raise FileNotFoundError("Windows libmpv has not been installed.")
            library = library.resolve(strict=True)
            self.dll_directory = os.add_dll_directory(str(library.parent))
            try:
                self.lib = C.CDLL(str(library))
            except OSError:
                self.dll_directory.close()
                raise
        elif getattr(sys, "frozen", False):
            self.lib = C.CDLL(str(Path(sys._MEIPASS) / "mpv" / "libmpv.2.dylib"))
        else:
            library = Path(os.environ.get("VION_LIBMPV", "/opt/homebrew/opt/mpv/lib/libmpv.dylib"))
            self.lib = C.CDLL(str(library))
        signatures = {
            "create": (Pointer,),
            "initialize": (C.c_int, Pointer),
            "set_option_string": (C.c_int, Pointer, C.c_char_p, C.c_char_p),
            "set_property_string": (C.c_int, Pointer, C.c_char_p, C.c_char_p),
            "command_node_async": (C.c_int, Pointer, C.c_uint64, C.POINTER(Node)),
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
            "render_context_update": (C.c_uint64, Pointer),
            "render_context_free": (None, Pointer),
        }
        for name, (result, *args) in signatures.items():
            function = getattr(self.lib, "mpv_" + name)
            function.restype = result
            function.argtypes = args
        # libmpv requires C numeric formatting even when Qt uses a localized UI.
        locale.setlocale(locale.LC_NUMERIC, "C")
        self.handle = self.lib.mpv_create()
        if not self.handle:
            raise RuntimeError("libmpv initialization failed")
        try:
            options = {
                "config": "no", "load-scripts": "no", "autoload-files": "no",
                "ytdl": "no", "vo": "libmpv", "hwdec": AUTO_DECODER if decoder == "hardware-only" else decoder,
                "tls-verify": "yes", "network-timeout": "10", "terminal": "no",
                "load-stats-overlay": "no", "load-osd-console": "no",
            }
            if decoder == "hardware-only":
                options["hwdec-software-fallback"] = "no"
            self.decoder = decoder
            self.hardware_only = decoder == "hardware-only"
            for key, value in options.items():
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

    def switch_decoder(self, decoder):
        if decoder not in DECODERS:
            raise ValueError("Unknown decoder mode")
        if decoder == self.decoder:
            return
        previous = self.decoder

        def apply(mode):
            only = mode == "hardware-only"
            for name, value in (
                ("hwdec-software-fallback", "no" if only else "3"),
                ("hwdec", AUTO_DECODER if only else mode),
            ):
                self.check(self.lib.mpv_set_property_string(self.handle, name.encode(), value.encode()))

        try:
            apply(decoder)
        except RuntimeError:
            try:
                apply(previous)
            except RuntimeError:
                pass
            raise
        self.decoder = decoder
        self.hardware_only = decoder == "hardware-only"

    def load(self, url, headers, playback=None):
        if not headers and not playback:
            self.command("loadfile", url, "replace")
            return
        options = dict(playback or {})
        for header, option in (("User-Agent", "user-agent"), ("Referer", "referrer")):
            if header in headers:
                options[option] = headers[header]
        if "Origin" in headers:
            options["http-header-fields"] = "Origin: " + headers["Origin"]
        keys = (C.c_char_p * len(options))(*(key.encode() for key in options))
        values = (Node * len(options))(*(string_node(value) for value in options.values()))
        option_map = NodeList(len(options), values, keys)
        arguments = (Node * 5)(
            string_node("loadfile"), string_node(url), string_node("replace"),
            Node(NodeValue(integer=-1), 4), Node(NodeValue(items=C.pointer(option_map)), 8),
        )
        array = NodeList(len(arguments), arguments, None)
        request = Node(NodeValue(items=C.pointer(array)), 7)
        self.check(self.lib.mpv_command_node_async(self.handle, 1, C.byref(request)))

    def property(self, name):
        pointer = self.lib.mpv_get_property_string(self.handle, name.encode())
        if pointer:
            try:
                return C.string_at(pointer).decode(errors="replace")
            finally:
                self.lib.mpv_free(pointer)
        return None

    def ffmpeg_capabilities(self):
        """Read capabilities from the FFmpeg libraries loaded by libmpv."""
        def function(name, result, *parameters):
            symbol = getattr(self.lib, name)
            symbol.restype = result
            symbol.argtypes = parameters
            return symbol

        details = {}
        for component in ("avformat", "avcodec"):
            try:
                version = function(f"{component}_version", C.c_uint)()
            except AttributeError:
                continue
            details[f"lib{component}"] = f"{version >> 16}.{(version >> 8) & 255}.{version & 255}"

        for label, name in (("Demultiplexers", "av_demuxer_iterate"), ("Decoders", "av_codec_iterate")):
            try:
                iterate = function(name, Pointer, C.POINTER(Pointer))
                is_decoder = function("av_codec_is_decoder", C.c_int, Pointer) if label == "Decoders" else None
            except AttributeError:
                continue
            iterator = Pointer()
            names = []
            while entry := iterate(C.byref(iterator)):
                if is_decoder is None or is_decoder(entry):
                    # The first field of both public FFmpeg structures is const char *name.
                    names.append(C.cast(entry, C.POINTER(C.c_char_p)).contents.value.decode())
            details[label] = ", ".join(sorted(names))

        try:
            enumerate_protocols = function("avio_enum_protocols", C.c_char_p, C.POINTER(Pointer), C.c_int)
        except AttributeError:
            return details
        iterator = Pointer()
        protocols = []
        while protocol := enumerate_protocols(C.byref(iterator), 0):
            protocols.append(protocol.decode())
        details["Input protocols"] = ", ".join(sorted(protocols))
        return details

    def observe_decoder_log(self):
        self.check(self.lib.mpv_request_log_messages(self.handle, b"v"))

    def events(self):
        while True:
            event = self.lib.mpv_wait_event(self.handle, 0).contents
            if event.id == 0:
                break
            if event.id == 2:
                log = C.cast(event.data, C.POINTER(LogMessage)).contents
                raw = log.text or b""
                text = raw.lower()
                header = re.search(rb"(?im)^\s*(?:header=)?retry-after:[ \t]*([^\r\n]+)", raw)
                if header is not None:
                    delay = retry_after_seconds(header[1].decode(errors="replace"), time.time())
                    if delay is not None:
                        yield "retry_after_seconds", delay
                code = re.search(rb"(?:http (?:error[ :]+|[0-9.]+[ :]+)|status(?: code)?[ :]+|returned error: )([45][0-9][0-9])\b", text)
                if code:
                    yield "http_status", int(code[1])
                elif b"certificate" in text and (b"fail" in text or b"verify" in text):
                    yield "network_error", "TLS certificate verification"
                elif b"connection timed out" in text or b"operation timed out" in text:
                    yield "network_error", "Network timeout"
                elif b"falling back to software decoding" in text:
                    yield "software_fallback", True
                elif DECODER_FAMILY.encode() in text and (b"fail" in text or b"error" in text):
                    yield "hardware_decode_error", True
            elif event.id == 5 and event.reply == 1 and event.error < 0:
                yield "error", self.lib.mpv_error_string(event.error).decode()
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
        if getattr(self, "dll_directory", None) is not None:
            self.dll_directory.close()
            self.dll_directory = None
