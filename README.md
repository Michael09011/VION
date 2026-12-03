# VION · Watch beyond.

VION is a native IPTV player for Apple Silicon. Qt hosts the libmpv video renderer and VideoToolbox can decode compatible streams. The current development build is 0.2.2.

## Start watching

1. Open VION and select **Add playlist** in the sidebar.
2. Import a local JSON/M3U playlist, register a remote playlist, or add an individual HTTP(S) stream.
3. Select a playlist and search or filter its channel list. Double-click a channel to play. Use **All Channels** for the combined library. Use the star button to toggle the selected channel's favorite status.
4. For schedules, open **Programme guide → EPG sources** and import XMLTV/XMLTV.GZ or add a URL. The multi-channel timeline supports date navigation, programme details and manual matching. Double-click a programme or press Return on the selected programme to play its channel.

Use the player header to toggle the sidebar and channel browser. The sidebar changes to icons at compact widths. Drag the divider beside the channel browser to resize it. Fullscreen controls appear on mouse movement.

Data stays in the standard user Application Support and Caches locations. Network requests go to registered sources and playing streams. Background EPG refresh and channel logo downloads are opt-in.

Use **Settings → About & Updates** to check the official GitHub Releases, view release notes or open the matching ARM64 download. Automatic checking runs every 24 hours and can be disabled. Alpha and beta updates are opt-in on stable installs.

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
