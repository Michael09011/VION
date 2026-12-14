"""Windows Shell application grouping for the VION executable and shortcut."""
import ctypes
import logging
import sys

APP_USER_MODEL_ID = "VION.Player.Windows"


def register_shell_identity():
    """Register the shell identity before Qt creates any windows."""
    if sys.platform != "win32":
        return
    try:
        setter = ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID
        setter.argtypes = (ctypes.c_wchar_p,)
        setter.restype = ctypes.c_long
        result = setter(APP_USER_MODEL_ID)
        if result < 0:
            logging.getLogger(__name__).warning("VION AppUserModelID failed: HRESULT %#x", result & 0xffffffff)
    except (AttributeError, OSError):
        logging.getLogger(__name__).warning("Windows could not register the VION taskbar identity")
