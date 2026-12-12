#!/bin/bash
# Create a distinct bundle and profile. Never turn this build into a production release.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
output=${VION_OUTPUT_DIR:-"$repo/outputs/runtime-preview"}
python_bin=${VION_PYTHON:-"$repo/.venv/bin/python"}
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/source"
git -C "$repo" archive HEAD | tar -x -C "$scratch/source"
cd "$scratch/source"
"$python_bin" - <<'PY'
from pathlib import Path
import re

p = Path("src/vion/version.py")
s = p.read_text()
s = re.sub(r'^APP_NAME = "[^"]+"$', 'APP_NAME = "VIONRuntimePreview"', s, flags=re.M)
s = re.sub(r'^BUNDLE_IDENTIFIER = "[^"]+"$', 'BUNDLE_IDENTIFIER = "com.vion.player.runtimepreview"', s, flags=re.M)
s = re.sub(r'^(VERSION = "[^"]+)("$)', r'\1-runtime-preview.1\2', s, flags=re.M)
p.write_text(s)
p = Path("src/vion/userdata.py")
s = p.read_text().replace('return support / "VION" / "VION" / DEFAULT_FILENAME',
                          'return support / "VIONRuntimePreview" / "VIONRuntimePreview" / DEFAULT_FILENAME')
s = s.replace("source = path if path.exists() else next(legacy_profiles(path), None)",
              "source = path if path.exists() else None")
p.write_text(s)
PY
export VION_PYTHON="$python_bin" VION_OUTPUT_DIR="$output" VION_BUILD_DIR="$scratch/build"
bash scripts/build-macos.sh
app="$output/VIONRuntimePreview.app"
test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist")" = com.vion.player.runtimepreview
test "$(lipo -archs "$app/Contents/MacOS/VIONRuntimePreview")" = arm64
codesign --verify --strict --deep "$app"
