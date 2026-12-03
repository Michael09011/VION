# VION development progress

## Baseline

Commit fe8999b verified ARM64 Qt framebuffer playback, H.264, HEVC, HLS, MPEG-TS, active VideoToolbox and sequential switching. Four private IPTV channels were sampled. Actual audible output and induced fallback remain unverified.

## Playlist and storage foundation

- Added bounded VidLync JSON and extended M3U parsing, direct HLS registration, and SQLite source/channel storage.
- Refresh applies atomically and retains favorites and recent history for stable provider IDs. Removing a source cascades to its channels.
- Five parser and SQLite tests passed.
- Next: connect the library to the normal desktop launch, build search, filters, and source controls, then add EPG and packaging.

## Desktop library and playback controls

- Standard launch opens a desktop workspace with source management, search, category/country filters, favorites and recent viewing.
- Player settings include volume, mute, themes, hardware decoder selection and bounded reconnect with exponential backoff.
- Tested background M3U import, search, favorite selection, rendered HTTP HEVC with VideoToolbox and recent playback persistence through the desktop.
- Next: integrate XMLTV management, programme browsing, diagnostics and current/next indicators.

## Programme guide and desktop polish

- Added XMLTV/GZIP import, bounded decompression, disabled DTDs and external XML resources, source priorities, manual overrides, a dated programme list and current/next programme indicators.
- Verified the public epg.pw Japan feed with 228 channels and 37,983 programmes. The EPGShare Japan file declares a DTD and was rejected by the parser. Only the verified feed is available as an explicit preset.
- Added an opt-in bounded logo cache, SVG icon controls, mini-player, aspect/audio/subtitle menus, fullscreen control hiding, and Korean/Japanese translations for the primary controls. Some supporting prompts still use English.
- Nine automated parser and storage tests passed. Desktop integration confirmed current programme and progress over actual HEVC playback.
- Next: audit the final ARM64 bundle, verify playback from the mounted DMG, and document remaining stability checks.
