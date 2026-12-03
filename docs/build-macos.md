# Build and test VION for Apple Silicon

## Local build

Use an ARM64 macOS host with Command Line Tools, ARM64 Python 3.11.0, and Homebrew's ARM64 mpv and its libraries. The build uses the installed Homebrew library versions; the generated native manifest records them. Rebuild on the oldest target macOS version you plan to support and verify on that version.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
sh scripts/build-macos.sh
.venv/bin/python scripts/audit-macos.py outputs/VION.app
```

The script finds libmpv's dylibs recursively, rewrites their Homebrew install names with bundle-relative paths, and invokes PyInstaller in ARM64 onedir mode. Build intermediates live under `build/`. The final `VION.app` and `VION.dmg` live under `outputs/`. `VION_PYTHON`, `VION_LIBMPV`, `VION_BUILD_DIR`, and `VION_OUTPUT_DIR` override the defaults. The native library override is intended for Homebrew Cellar installations.

The disk image contains the app and an Applications shortcut. Mount the image and drag VION into Applications to install. This build uses local ad-hoc signing and lacks Developer ID notarization. macOS can restrict a quarantined copy; no system security settings were changed. Review [third-party notices](../THIRD_PARTY_NOTICES.md) before public distribution.

## Reproduce desktop playback checks

```sh
mkdir -p build/fixtures
ffmpeg -loglevel error -y -f lavfi -i testsrc2=size=640x360:rate=25 \
  -f lavfi -i sine=frequency=440 -t 12 -c:v libx265 -c:a aac build/fixtures/hevc.ts
PYTHONPATH=src .venv/bin/python scripts/smoke-desktop.py build/fixtures
outputs/VION.app/Contents/MacOS/VION --probe --timeout 8 build/fixtures/hevc.ts
```

The desktop smoke test starts a local HTTP server and checks playlist import, search, favorites, recent history and the programme overlay with synthetic media. It uses a temporary database and writes no private playlists. A separate private test may be run using the probe and `--limit`.

## 0.2.0 layout and decoder regression checks

The build creates the app's Retina iconset from the checked-in SVG and sets the macOS bundle version from `vion.version`. The existing bundle identifier keeps the Application Support library and settings available after a 0.1 upgrade.

```sh
PYTHONPATH=src .venv/bin/python scripts/smoke-layout.py \
  build/fixtures/hevc.ts build/layout-check --language ko
```

Run the layout check with `en`, `ko`, or `ja`. It creates a temporary five-channel library and XMLTV fixture, renders actual HEVC frames, and captures wide, compact, channels-hidden, empty and timeline views.

To exercise automatic hardware fallback, generate a valid HEVC sample whose 12-bit 4:4:4 profile cannot be decoded by VideoToolbox on the validation host. The default decoder must still be `videotoolbox-copy`.

```sh
ffmpeg -i build/fixtures/hevc.ts -t 6 -c:v libx265 -pix_fmt yuv444p12le \
  -tag:v hvc1 -c:a aac build/fixtures/hevc-444-12bit.mp4
outputs/VION.app/Contents/MacOS/VION --probe --timeout 12 build/fixtures/hevc-444-12bit.mp4
```

The probe reports rendered frames, the actual decoder, decoder error signals and whether macOS HAL reports active audio output from the VION process. Physical loudspeaker/headphone output requires an audible check at the host.
