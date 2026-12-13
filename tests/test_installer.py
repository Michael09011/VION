import plistlib
from pathlib import Path
import subprocess
import os
import tempfile
import unittest

from vion.installer import REPLACE, validate_location
from vion.version import BUNDLE_IDENTIFIER


class InstallerTests(unittest.TestCase):
    def bundle(self, path, identifier):
        (path / "Contents").mkdir(parents=True)
        (path / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": identifier}))

    def test_location_and_bundle_identity(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            trusted = home / "VION.app"
            self.bundle(trusted, BUNDLE_IDENTIFIER)
            self.assertEqual(validate_location(trusted, [home]), trusted)
            with self.assertRaises(ValueError):
                validate_location(trusted, [home / "Applications"])
            other = home / "Other.app"
            self.bundle(other, "com.example.Other")
            with self.assertRaises(ValueError):
                validate_location(other, [home])

    @unittest.skipIf(os.name == "nt", "The macOS bundle replacement script requires POSIX /bin/sh")
    def test_replacement_and_rollback_keep_original(self):
        for opener, expected_code, expected_installed in (
            ("/usr/bin/true", 0, "new"), ("/usr/bin/false", 4, "old"),
        ):
            with tempfile.TemporaryDirectory() as root:
                installed, staged, backup = (Path(root) / x for x in ("installed", "staged", "backup"))
                self.bundle(installed, BUNDLE_IDENTIFIER)
                self.bundle(staged, BUNDLE_IDENTIFIER)
                (installed / "version").write_text("old")
                (staged / "version").write_text("new")
                result = subprocess.run(
                    ["/bin/sh", "-c", REPLACE, "fixture", "2147483647", str(installed),
                     str(staged), str(backup), opener], check=False,
                )
                self.assertEqual(result.returncode, expected_code)
                self.assertEqual((installed / "version").read_text(), expected_installed)
                if expected_code == 0:
                    self.assertEqual((backup / "version").read_text(), "old")
