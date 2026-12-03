# VION 0.2.1 Japanese M3U playback comparison

2026-12-04 KST. Both VION versions were tested on the same Apple Silicon host and the same downloaded 18-entry M3U snapshot. Success means visible Qt framebuffer output. The installed release app additionally rechecked the four recovered channels and MNB World.

VidLync source and parsers were inspected read-only. The built-in Electron player and its external mpv integration were not launched under the task constraints. Their runtime results remain unverified. Consequently the four cross-product outcome categories cannot be assigned from this run.

| Channel | VidLync built-in | VidLync external mpv | VION 0.2.0 | VION 0.2.1 | Failure cause / evidence |
| --- | --- | --- | --- | --- | --- |
| Cartoon Network (Japan) HD | Unverified | Unverified | Video | Video | — |
| CGNTV Japan (1080p) | Unverified | Unverified | Video | Video | — |
| CNNj (1080p) | Unverified | Unverified | Video | Video | — |
| Disney Channel (Japan) | Unverified | Unverified | Video | Video | — |
| Fuji TV [Not 24/7] | Unverified | Unverified | Failed | Video | Fails when the M3U Referer is omitted; passes with it |
| GSTV (720p) | Unverified | Unverified | Video | Video | — |
| MNB World (1080p) | Unverified | Unverified | Failed | Failed | HTTP 200 DASH MPD; bundled libavformat has no DASH demuxer |
| MTV (Japan) | Unverified | Unverified | Video | Video | — |
| NHK General TV JOJG-DTV (1080i) | Unverified | Unverified | Video | Video | — |
| Nippon TV | Unverified | Unverified | Failed | Video | Fails when the M3U Referer is omitted; passes with it |
| QVC (Japan) (1080p) | Unverified | Unverified | Video | Video | — |
| Sakuranbo TV (1080i) | Unverified | Unverified | Video | Video | — |
| Shop Channel (1080p) [Not 24/7] | Unverified | Unverified | Video | Video | — |
| TV Asahi [Not 24/7] | Unverified | Unverified | Failed | Video | Fails when the M3U Referer is omitted; passes with it |
| TV Tokyo | Unverified | Unverified | Failed | Video | Fails when the M3U Referer is omitted; passes with it |
| TV-U Yamagata (1080i) | Unverified | Unverified | Video | Video | — |
| Weathernews (720p) | Unverified | Unverified | Video | Video | — |
| YTS Yamagata TV (1080i) | Unverified | Unverified | Video | Video | — |

Overall VION video output changed from **13/18** to **17/18**. In 0.2.1, all 17 successful channels also reported active CoreAudio process output. Audible listening remains unverified. MNB World's response was application/dash+xml and the actual bundled libavformat exposed HLS but returned no input format for DASH. The HTTP result alone was not counted as playback.

A local controlled server verified User-Agent, Referer and Origin on a fragmented MP4 HLS manifest, initialization file and segment. The next MPEG-TS play succeeded under a server rule rejecting any header inherited from the preceding file. Stream URLs and headers are never included in the probe's output.

Installed-app regression from the separate real JSON fixture: NTV HD, TBS News and TBS HD rendered 1080p HEVC with videotoolbox-copy and active CoreAudio. No source-specific change to TLS verification, hardware defaults, chosen audio/video tracks, buffer strategy or global network settings was required for the four recovered channels.

To complete the VidLync-specific comparison, start by checking MNB World and the four Referer-sensitive rows (Fuji TV, Nippon TV, TV Asahi and TV Tokyo) separately in VidLync built-in and external mpv modes on the same snapshot.
