# VION · Watch beyond.

VION is a native IPTV player for Apple Silicon. Qt hosts the libmpv video renderer and VideoToolbox can decode compatible streams. The project is in the 0.1.0 Alpha stage.

## Start watching

1. Open VION and select **IPTV sources**.
2. Import a local JSON/M3U playlist, register a remote playlist, or add an individual HTTP(S) stream.
3. Search or filter the channel list and double-click a channel to play. Use the star button to toggle the selected channel's favorite status.
4. For schedules, open **Programme guide → EPG sources** and import XMLTV/XMLTV.GZ or add a URL. The guide also offers a verified Japan XMLTV preset.

Data stays in the standard user Application Support and Caches locations. Network requests go to registered sources and playing streams. Background EPG refresh and channel logo downloads are opt-in.

## Develop

Use Python 3.11.0 ARM64, the Apple Command Line Tools, and the Homebrew ARM64 libmpv 0.42.0_1 build. The source app loads libmpv from `/opt/homebrew/opt/mpv/lib/libmpv.dylib`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m vion.app
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

The probe mode reports actual framebuffer output and engine diagnostics. Use an external playlist path to keep private channel addresses out of version control.

```sh
PYTHONPATH=src .venv/bin/python -m vion.app --probe --limit 4 --playlist /path/to/playlist.json
```

See [ARM64 build instructions](docs/build-macos.md), [playback checks](docs/playback.md), [progress](PROGRESS.md), and [third-party notices](THIRD_PARTY_NOTICES.md).
