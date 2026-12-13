#!/bin/sh
set -eu
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; then
  echo "VION ARM64 packaging requires an Apple Silicon macOS host." >&2
  exit 1
fi
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
python_bin=${VION_PYTHON:-.venv/bin/python}
mpv_library=${VION_LIBMPV:-/opt/homebrew/opt/mpv/lib/libmpv.2.dylib}
build_dir=${VION_BUILD_DIR:-"$repo/build"}
output_dir=${VION_OUTPUT_DIR:-"$repo/outputs"}
identity=$(PYTHONPATH="$repo/src" "$python_bin" -c   'from vion.version import APP_NAME, APP_BUNDLE, BUNDLE_IDENTIFIER, DMG_NAME; print(APP_NAME, APP_BUNDLE, BUNDLE_IDENTIFIER, DMG_NAME)')
set -- $identity
app_name=$1
app_bundle=$2
bundle_id=$3
dmg_name=$4
mkdir -p "$build_dir" "$output_dir"
native_dir=$(mktemp -d "$build_dir/mpv.XXXXXX")
image_dir=$(mktemp -d "$build_dir/image.XXXXXX")
trap 'rm -rf "$native_dir" "$native_dir.licenses" "$image_dir"' EXIT
set -- "$mpv_library" "$native_dir"
if [ -n "${VION_LIBAVFORMAT:-}" ]; then
  set -- "$@" --avformat "$VION_LIBAVFORMAT"
fi
"$python_bin" scripts/bundle_mpv.py "$@"
"$python_bin" scripts/make-icon.py src/vion/assets/brand.svg "$native_dir/VION.iconset"
iconutil -c icns "$native_dir/VION.iconset" -o "$native_dir/VION.icns"
"$python_bin" -m PyInstaller --noconfirm --name "$app_name" --windowed --onedir \
  --icon "$native_dir/VION.icns" \
  --target-architecture arm64 --osx-bundle-identifier "$bundle_id" \
  --paths src --add-binary "$native_dir/*.dylib:mpv" \
  --add-data "$repo/src/vion/assets:vion/assets" \
  --add-data "$repo/LICENSE:." \
  --add-data "$repo/LICENSING.md:." \
  --add-data "$repo/THIRD_PARTY_NOTICES.md:." \
  --add-data "$native_dir.licenses:native-licenses" \
  --add-data "$native_dir.licenses/native-dependencies.txt:." \
  --workpath "$build_dir/pyinstaller" --distpath "$output_dir" --specpath "$build_dir" \
  "${VION_LAUNCHER:-packaging/launcher.py}"
PYTHONPATH="$repo/src" "$python_bin" - "$output_dir/$app_bundle/Contents/Info.plist" <<'PYTHON'
from pathlib import Path
import plistlib
import sys
from vion.version import APP_NAME, BUILD_NUMBER, BUNDLE_IDENTIFIER, MACOS_VERSION, VERSION

metadata = Path(sys.argv[1])
properties = plistlib.loads(metadata.read_bytes())
assert properties["CFBundleIdentifier"] == BUNDLE_IDENTIFIER
properties.update(
    CFBundleName=APP_NAME, CFBundleDisplayName=APP_NAME,
    CFBundleShortVersionString=MACOS_VERSION, CFBundleVersion=BUILD_NUMBER,
    VIONSemanticVersion=VERSION,
)
metadata.write_bytes(plistlib.dumps(properties))
PYTHON
codesign --force --sign - "$output_dir/$app_bundle"
codesign --verify --deep --strict "$output_dir/$app_bundle"
ditto "$output_dir/$app_bundle" "$image_dir/$app_bundle"
ln -s /Applications "$image_dir/Applications"
hdiutil create -ov -volname "$app_name" -srcfolder "$image_dir" -format UDZO "$output_dir/$dmg_name"
hdiutil verify "$output_dir/$dmg_name"
(cd "$output_dir" && shasum -a 256 "$dmg_name" > "$dmg_name.sha256")
