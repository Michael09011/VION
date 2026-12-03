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

## ARM64 packaging and stability validation

- Added a reproducible PyInstaller/hdiutil build with bundled Python, Qt and relocated libmpv plus its transitive native libraries (see the generated manifest).
- The audit verified 203 ARM64-compatible Mach-O files, the Qt Cocoa plugin, bundled Python, dependency paths and the ad-hoc signature.
- Mounted the DMG, verified its Applications shortcut, copied the app into a temporary installation directory, and relaunched the copy via LaunchServices.
- Mounted app rendered HEVC with VideoToolbox during a 60.76-second observation. The installation copy rendered NTV HD, TBS News and TBS HD at 1080p/30fps HEVC using videotoolbox-copy. Real-channel retesting was limited to these three channels.
- Verified injected HTTP 404 followed by app-driven reconnect and visible HEVC output. Unit tests: 12 passed.
- Remaining: audible output listening check, an induced VideoToolbox initialization failure, extended multi-hour soak, testing on another Apple Silicon Mac, and completion of the full Korean/Japanese copy. The playlist and EPG controls implement a dated programme list; a graphical multi-channel timeline is pending. Public distribution requires an approved release, completed corresponding-source obligations and any desired notarization.

## 0.2.0 desktop and EPG

- Tagged the stable Alpha at 26a9200 as v0.1.0-alpha. Development uses the v0.2.0 branch.
- Built an adaptive text/icon rail and collapsible, resizable channel browser. Channel rows show available logos, favorites and current programmes. Player metadata reflects the active stream, codec and dimensions.
- Added a branded empty view, loading/error status, now/next programme area, native transport controls and full-screen hover controls outside the OpenGL surface.
- Added a date-driven EPG grid with fixed channel/time headers, programme selection, keyboard navigation and source/mapping diagnostics.
- Captured and inspected the native application at 1260×760, 790×500 and 600×385 logical points with English, Korean and Japanese UI. Improved the compact filter labels and guide date control after the first pass.
- All 12 unit tests passed, along with desktop import, search, favorite, programme labels and injected HTTP 404 reconnect.

## 0.2.0 package and regression results

- Built standalone ARM64 VION.app and VION.dmg with the VION icon and version metadata. The app bundle kept the original identifier to preserve settings and the channel database.
- Audited 203 ARM64-compatible Mach-O binaries, verified the local ad-hoc signature and disk image checksum, mounted the DMG and exercised its installation copy via LaunchServices.
- On the packaged build, three existing 1080p HEVC IPTV channels rendered using videotoolbox-copy and reported active VION CoreAudio output. The mounted build advanced video and audio for 150.692 seconds without reported buffering or engine error.
- A valid 12-bit 4:4:4 HEVC fixture produced a VideoToolbox error and rendered using software decoding under the same default setting. Fullscreen hover/hide and continued rendering also passed.
- Remaining: physical speaker/headphone listening check, multi-hour soak and another physical Mac. The local bundle is ad-hoc signed and not notarized.

## 0.2.1 playlist and compatibility investigation

- Preserved 0f5116e with the v0.2.0-stable tag and began work on v0.2.1.
- Reviewed VidLync source read-only. Its parser supports legacy JSON field aliases, source-relative URLs, metadata-only channel aliases and per-entry M3U User-Agent/Referer. Its built-in playback and separate mpv adapter were inspected without launching Electron.
- The supplied Japan and Korea M3U URLs were HTTP 200. The supplied JP JSON GitHub Raw URL was HTTP 404. The previously provided local JSON imported 58 of 58 channels in both VION versions and the VidLync parser.
- Added robust JSON and M3U ingestion, per-source migration, and validated per-file libmpv request headers. Same-snapshot Japan M3U playback improved from 13/18 to 17/18. Removing Referer alone reproduced the four fixed failures in the new engine.
- MNB World remains unresolved in this build. The endpoint returned DASH MPD and the current FFmpeg build does not list a DASH manifest demuxer.

## 0.2.1 playlist workspace

- Added an independently selectable playlist section and a dedicated management page. Add/Edit uses one inline form with auto format detection and optional playback HTTP headers.
- Channels, filters and counts follow the selected playlist. All Channels is the combined view. Changing the visible playlist leaves active playback intact and transport navigation uses the current channel's playlist.
- The migration retains row IDs, favorites, recent viewing and EPG mappings. Refresh failures record status without replacing the last usable channels.
- Passed 16 automated tests and a native desktop smoke run using the two remote M3U sources and local JP JSON. Verified independent lists, search/category filtering, the remote JSON HTTP 404, frame output, continued playback on browsing change, scoped next channel, refresh and storage reopen.
- A local fMP4/HLS fixture validated User-Agent, Referer and Origin on playlist, init and segment requests. The next MPEG-TS stream played without inheriting the previous headers.

## 0.2.1 ARM64 package and final checks

- Built the 0.2.1 ARM64 app and disk image and verified its ad-hoc signature and mounted installation copy. Audited 203 ARM64-compatible Mach-O files.
- A separately frozen QA launcher installed from a QA DMG exercised the same shipped UI modules with all three external playlist inputs. The release DMG copy independently passed the three-channel HEVC regression, the four restored Japan M3U channels, and the fMP4 HLS/TS header isolation test.
- Verified that the release's libavformat supports HLS and lacks a DASH demuxer. MNB World returned HTTP 200 with a DASH MPD, so it remains unavailable in this build.
- Remaining verification: VidLync live playback in both modes and physical speaker/headphone listening. The release bundle is ad-hoc signed and is not notarized.

## 0.2.2 version management and update discovery

- Preserved stable 0.2.1 at 6ba6005 with the v0.2.1-stable tag and started release/0.2.2.
- Confirmed the existing Git origin and com.vion.player bundle identifier. Unified Python, UI, Info.plist and DMG version settings in vion/version.py.
- Added asynchronous unauthenticated GitHub Releases checks with separate stable and preview channels, a 24-hour schedule, per-channel cache, rate-limit awareness and official asset URL validation.
- Added About, check and release links in the application menu and Settings. Release notes display as plain text and a release notification can be opened without stopping playback.
- Live GitHub checks confirmed latest returned HTTP 404 and the public release list returned 200 with no releases. Equal, newer, preview, offline and rate-limited states passed mocked API and native UI verification.
- The upgrade smoke test replaced a frozen 0.2.1 app with a frozen 0.2.2 app at one temporary Applications path, preserving playlist database, defaults, EPG mappings, favorites, recent history and window geometry in the same isolated profile.

## 0.2.2 final verification

- Twenty-three unit tests and native About smoke checks passed. The real repository had no published release. Simulated responses verified the update link, version verdicts, cache reuse, offline and rate-limit states during video playback.
- The standard DMG contained VION.app with com.vion.player and 0.2.2 build 202. SHA-256, mounted app signatures and 203 ARM64 binaries verified.
- Stable and updated packages rendered the controlled HEVC file and HTTP fixtures. The initial live HLS probe failed; the subsequent new/old/new comparison gave 3/3 video with videotoolbox-copy in all three runs. See docs/update-validation-0.2.2.md.
- Local release tag and release notes prepared. Public release/upload remains pending approval.

## 0.2.3 fullscreen

- The fullscreen player consumes the full client area. The same video widget, libmpv renderer and CoreAudio session stay active while the transport row is detached from the layout and drawn over the video as a Qt sibling.
- The transport and cursor hide after three seconds of inactivity and reappear with mouse input. The normal splitter sizes, margins, aspect preference and control layout are restored on ESC.
- A local HEVC fixture and two actual broadcasts (NTV HD and TBS HD) passed three fullscreen/ESC cycles each. The checks saw advancing audio/video clocks, no playback restart or reconnect, and an unchanged 3360×2100 Retina framebuffer when controls hid and reappeared. The TBS HD run also exercised the popup timeout.
- All 23 unit tests passed. The rebuilt signed ARM64 app and DMG checksum passed audit, and the installation copy rendered the local HEVC fixture via videotoolbox-copy.
