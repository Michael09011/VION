"""Read macOS HAL output state for the VION process without recording audio."""
import ctypes as C
import os


class PropertyAddress(C.Structure):
    _fields_ = [(key, C.c_uint32) for key in ("selector", "scope", "element")]


def process_output_active():
    try:
        core_audio = C.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    except OSError:
        return None
    getter = core_audio.AudioObjectGetPropertyData
    getter.argtypes = [
        C.c_uint32, C.POINTER(PropertyAddress), C.c_uint32, C.c_void_p,
        C.POINTER(C.c_uint32), C.c_void_p,
    ]
    getter.restype = C.c_int32

    def property_value(identifier, selector, qualifier=None):
        address = PropertyAddress(int.from_bytes(selector, "big"), int.from_bytes(b"glob", "big"), 0)
        value = C.c_uint32()
        length = C.c_uint32(C.sizeof(value))
        result = getter(
            identifier, C.byref(address), C.sizeof(qualifier) if qualifier is not None else 0,
            C.byref(qualifier) if qualifier is not None else None, C.byref(length), C.byref(value),
        )
        return value.value if result == 0 else None

    # The process properties are available on macOS 14.2 and later.
    process = property_value(1, b"id2p", C.c_int32(os.getpid()))
    active = property_value(process, b"piro") if process else None
    return bool(active) if active is not None else None
