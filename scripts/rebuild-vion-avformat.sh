#!/bin/bash
# Run from an extracted FFmpeg 9.1 source tree on the ARM64 verification host.
# Requires pkgconf and the Homebrew FFmpeg 9.1 library dependencies.
set -euo pipefail

[[ $(uname -s) == Darwin && $(uname -m) == arm64 ]]
sdk=$(xcrun --show-sdk-path)
pkgconf=${PKGCONF:-pkgconf}
mkdir -p .vion-pkgconfig
xml_version=$(sed -n 's/^#define LIBXML_DOTTED_VERSION "\(.*\)"/\1/p' \
  "$sdk/usr/include/libxml2/libxml/xmlversion.h")
cat > .vion-pkgconfig/libxml-2.0.pc <<PC
Name: libxml2
Description: macOS SDK libxml2
Version: $xml_version
Libs: -lxml2
Cflags: -I$sdk/usr/include
PC
brew_pc=$(find /opt/homebrew/opt -type l -exec sh -c '
  for prefix do
    if [ -d "$prefix/lib/pkgconfig" ]; then
      printf "%s:" "$prefix/lib/pkgconfig"
    fi
  done
' sh {} +)
export PKG_CONFIG_PATH="$PWD/.vion-pkgconfig:$brew_pc${PKG_CONFIG_PATH:-}"

./configure --pkg-config="$pkgconf" --prefix="$PWD/.vion-install" \
  --enable-shared --disable-static --enable-pthreads --enable-version3 --enable-gpl \
  --disable-programs --disable-doc \
  --enable-libsvtav1 --enable-libopus --enable-libx264 --enable-libmp3lame \
  --enable-libdav1d --enable-libvmaf --enable-libvpx --enable-libx265 \
  --enable-openssl --enable-libxml2 --enable-videotoolbox --enable-audiotoolbox \
  --disable-libxcb --disable-xlib --enable-neon \
  --extra-cflags="-I$sdk/usr/include/libxml2 -I/opt/homebrew/opt/lame/include -I/opt/homebrew/opt/openssl@4/include" \
  --extra-ldflags="-L/opt/homebrew/opt/ffmpeg/lib -L/opt/homebrew/opt/lame/lib -L/opt/homebrew/opt/openssl@4/lib"

grep -qx '#define CONFIG_DASH_DEMUXER 1' config_components.h
make -j "${VION_JOBS:-8}" DEP_LIBS= libavformat/libavformat.63.dylib
replacement=$PWD/ffmpeg-9.1-libxml2
mkdir -p "$replacement"
cp libavformat/libavformat.63.dylib COPYING* LICENSE.md "$replacement/"
printf 'VION_LIBAVFORMAT=%s/libavformat.63.dylib\n' "$replacement"
