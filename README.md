# VION · Watch beyond.

macOS ARM64 native IPTV player prototype · 0.1.0 Alpha development

## Development setup

Use ARM64 Python 3.11.0, macOS 13 or newer, and the ARM64 Homebrew libmpv 0.42.0_1 build. VION loads the development library from /opt/homebrew/opt/mpv/lib/libmpv.dylib.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m vion.app /path/to/video.mp4
```

To play from a VidLync-format JSON playlist, pass its external path. Probe mode prints one JSON record per attempted channel, with stream addresses omitted.

```sh
PYTHONPATH=src .venv/bin/python -m vion.app --playlist ~/Downloads/tv.json
PYTHONPATH=src .venv/bin/python -m vion.app --probe --limit 4 --playlist ~/Downloads/tv.json
```

See [the compatibility report](docs/playback.md) and [third-party notices](THIRD_PARTY_NOTICES.md).
