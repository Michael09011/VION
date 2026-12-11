"""Release identity shared by the Python application and macOS packaging."""
import re

APP_NAME = "VION"
VERSION = "0.3.0"
BUILD_NUMBER = "300"
BUNDLE_IDENTIFIER = "com.vion.player"
REPOSITORY = "Michael09011/VION"

MACOS_VERSION = re.split(r"[-+]", VERSION, maxsplit=1)[0]
APP_BUNDLE = f"{APP_NAME}.app"
DMG_NAME = f"{APP_NAME}-{VERSION}-arm64.dmg"
REPOSITORY_URL = f"https://github.com/{REPOSITORY}"
RELEASES_URL = f"{REPOSITORY_URL}/releases"
