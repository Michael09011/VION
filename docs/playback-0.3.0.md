# VION 0.3.0 playback validation

The source build keeps the existing Qt and libmpv OpenGL renderer. It accepts a `VION_LIBMPV` path for development. The packaged app resolves libmpv from its bundle. ARM64 packaging still uses the macOS CLI build documented in [Build for Apple Silicon](build-macos.md).

## Verified in Linux development

Debian libmpv 0.40.0 with FFmpeg 7.1.5 (libavformat 61.7.103 and libavcodec 61.19.101) rendered synthetic HEVC MPEG-TS, H.264 HLS, H.264 DASH with fragmented MP4 segments, and H.264 HTTP-FLV. A local server redirected the FLV request to an extensionless endpoint and checked the playlist's User-Agent. The same player rendered HLS AES-128 using the key URI in a synthetic manifest. These checks demonstrate software video decoding with this Linux library set.

The Linux runtime reported 372 demultiplexer names and aliases and 537 decoder implementations. The inventory included HLS, DASH, MPEG-TS, FLV, Matroska, and H.264, HEVC, VP9 and AV1. An inventory entry establishes availability in the library. Playback validation covers the fixtures above.

In a warmed-up local probe, the first visible frame took 0.17–0.26 seconds for HLS, encrypted HLS, DASH and HTTP-FLV. Process CPU averaged 99–104% of one logical CPU and peak RSS was approximately 202–223 MiB over the short observations. This was a software-only development run with a virtual display. Apple Silicon measurements and long-duration tests remain pending.

## Playlist request headers

VION accepts User-Agent, Referer and Origin from JSON channel headers, M3U EXTINF, EXTVLCOPT and KODIPROP `inputstream.adaptive.stream_headers`. It also reads percent-encoded header options following a vertical bar in a stream URL. URL options override channel metadata, and channel metadata overrides playlist defaults. The same playback path supplies these options for a channel selected from Favorites.

The importer accepts only these three header names. Authorization, Cookie, arbitrary headers and Kodi license options are unsupported. TLS verification remains enabled. Keep live playlists and credentials outside the repository.

## Remaining platform and format validation

- Apple Silicon is required to verify VideoToolbox, hardware-only behavior, automatic fallback, the bundled FFmpeg feature set, signing and the final ARM64 app and DMG.
- ClearKey, SAMPLE-AES, CENC and CBCS playback and detection remain unverified. VION currently uses libmpv directly and has no official DRM license backend. Widevine requires an authorized CDM integration, FairPlay requires an authorized Apple playback and key delivery integration, and PlayReady requires a supported licensed client and license integration.
- The source change includes no rebuild of libmpv or its dependencies. Support for LL-HLS, Smooth Streaming, RTSP, RTMP, multicast and SRT remains unverified by this run.
