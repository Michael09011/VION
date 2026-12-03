#!/bin/sh
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
python_bin=${VION_PYTHON:-.venv/bin/python}
mpv_library=${VION_LIBMPV:-/opt/homebrew/opt/mpv/lib/libmpv.2.dylib}
build_dir=${VION_BUILD_DIR:-"$repo/build"}
output_dir=${VION_OUTPUT_DIR:-"$repo/outputs"}
mkdir -p "$build_dir" "$output_dir"
native_dir=$(mktemp -d "$build_dir/mpv.XXXXXX")
image_dir=$(mktemp -d "$build_dir/image.XXXXXX")
trap 'rm -rf "$native_dir" "$native_dir.licenses" "$image_dir"' EXIT
"$python_bin" scripts/bundle_mpv.py "$mpv_library" "$native_dir"
"$python_bin" -m PyInstaller --noconfirm --name VION --windowed --onedir \
  --target-architecture arm64 --osx-bundle-identifier com.vion.player \
  --paths src --add-binary "$native_dir/*.dylib:mpv" \
  --add-data "$repo/THIRD_PARTY_NOTICES.md:." \
  --add-data "$native_dir.licenses:native-licenses" \
  --add-data "$native_dir.licenses/native-dependencies.txt:." \
  --workpath "$build_dir/pyinstaller" --distpath "$output_dir" --specpath "$build_dir" \
  packaging/launcher.py
codesign --verify --deep --strict "$output_dir/VION.app"
ditto "$output_dir/VION.app" "$image_dir/VION.app"
ln -s /Applications "$image_dir/Applications"
hdiutil create -ov -volname VION -srcfolder "$image_dir" -format UDZO "$output_dir/VION.dmg"
hdiutil verify "$output_dir/VION.dmg"
