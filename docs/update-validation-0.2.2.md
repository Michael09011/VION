# VION 0.2.2 update verification

Tested on Apple Silicon on 2026-12-04 KST. The working origin is the public GitHub repository Michael09011/VION. Its latest stable endpoint returned HTTP 404 and its releases list returned HTTP 200 with no published releases. The installed application represented this as no published stable release.

## Version, errors and downloads

- The native About screen displayed VION 0.2.2, build 202, ARM64, libmpv v0.42.0, and the official repository. The app and bundle display names are VION.
- SemVer tests cover numeric comparison, ignored build metadata, prerelease ordering, stable/preview selection, draft filtering and pagination. The update window was exercised with simulated equal, newer, beta, offline and rate-limit responses while actual HEVC video continued playing.
- A successful result was reused without issuing another automatic request during its 24-hour interval. Automatic scheduling could be turned off. After a failed lookup the UI marked its old release as cached and withheld a current-version verdict.
- The simulated ARM64 asset was accepted only on the official GitHub repository/release path. With no valid ARM64 asset the link falls back to the official release page. There is no public asset to download from the real repository yet.

## Installed bundle and persistent data

The standard release DMG verified against its SHA-256, mounted, and contained VION.app with an Applications shortcut. The copied app passed signature verification and an audit of 203 ARM64-compatible Mach-O binaries. Its Info.plist retained com.vion.player, marketing version 0.2.2 and build 202.

An isolated upgrade harness built with the actual 0.2.1 and 0.2.2 application sources installed and replaced a frozen VION.app at the same temporary Applications path. It verified the same standard data location, JSON and M3U source rows, favorites, recent history, EPG source and manual mapping, last channel, language/theme/audio/player preferences, size and window position. The user's library was kept outside the test profile.

## Playback regression

The release copy from the DMG and the stable 0.2.1 app both rendered the same HEVC MP4, MPEG-TS file and MPEG-TS over local HTTP using videotoolbox-copy. The initial 0.2.2 live HLS attempt reported a loading error for all three private samples. In the repeated 0.2.2 → 0.2.1 → 0.2.2 comparison, NTV HD, TBS News and TBS HD rendered in every run using videotoolbox-copy. The original failure was intermittent in this test set. Its upstream cause was not established. Player/render source and the embedded libmpv binary were compared with 0.2.1 and matched.

The build is ad-hoc signed, without Developer ID notarization. Public release/upload remains pending approval.
