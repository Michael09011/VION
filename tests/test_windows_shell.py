import ctypes
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from vion import windows_shell


class WindowsShellTests(unittest.TestCase):
    def test_sets_same_identity_as_installer_shortcut(self):
        installer = Path(__file__).resolve().parents[1] / "packaging" / "VION-Windows.iss"
        self.assertIn(f'AppUserModelID: "{windows_shell.APP_USER_MODEL_ID}"', installer.read_text(encoding="utf-8"))
        dll = Mock()
        setter = dll.SetCurrentProcessExplicitAppUserModelID
        setter.return_value = 0
        with patch.object(windows_shell.sys, "platform", "win32"), patch.object(ctypes, "WinDLL", return_value=dll, create=True):
            windows_shell.register_shell_identity()
        setter.assert_called_once_with(windows_shell.APP_USER_MODEL_ID)
        self.assertEqual(setter.argtypes, (ctypes.c_wchar_p,))
        self.assertEqual(setter.restype, ctypes.c_long)

    def test_shell_error_does_not_prevent_startup(self):
        dll = Mock()
        dll.SetCurrentProcessExplicitAppUserModelID.return_value = -2147467259
        with patch.object(windows_shell.sys, "platform", "win32"), patch.object(ctypes, "WinDLL", return_value=dll, create=True):
            with self.assertLogs("vion.windows_shell", level="WARNING"):
                windows_shell.register_shell_identity()
