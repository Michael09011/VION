# macOS ARM64 playback checks

Test host: macOS 27.2 (26B123), ARM64, Python 3.11.0, Qt 6.10.3, Homebrew libmpv 0.42.0_1, Apple Command Line Tools. Video output was sampled from the Qt OpenGL framebuffer after libmpv signalled playback restart.

| Channel | Opened / video | Video / audio | Resolution / FPS | Decoder | First frame | Buffering observed | Mean process CPU | Process peak RSS |
| --- | --- | --- | --- | --- | ---: | --- | ---: | ---: |
| NTV HD | Yes / yes | HEVC / AAC | 1920×1080 / 30 | videotoolbox-copy | 1.362 s | No | 19.2% | 271 MiB |
| TBS News | Yes / yes | HEVC / AAC | 1920×1080 / 30 | videotoolbox-copy | 1.184 s | No | 6.6% | 290 MiB |
| TBS HD | Yes / yes | HEVC / AAC | 1920×1080 / 30 | videotoolbox-copy | 2.563 s | No | 9.7% | 294 MiB |
| Fuji TV HD | Yes / yes | HEVC / AAC | 1920×1080 / 30 | videotoolbox-copy | 1.246 s | No | 13.8% | 307 MiB |

All four HLS channels opened sequentially in the same player, with CoreAudio active and no reported engine error during the sample interval. Audible output requires manual verification. Peak RSS is cumulative for the process. The initial full-list run was superseded by a four-channel run with stricter frame attribution.

Synthetic fixtures rendered H.264 and HEVC MP4, H.264 HLS over local HTTP, and HEVC MPEG-TS over local HTTP. HEVC also rendered with the direct videotoolbox decoder and with software decoding forced. Automatic fallback on an induced hardware initialization failure remains untested. Window resizing, full screen, and renderer/engine release were checked with synthetic H.264. Long-running playback remains untested.

## Packaged regression · 2026-12-04 KST

| Channel | Qt video | Video / audio | Resolution / FPS | Decoder | First frame | Buffering observed | Mean process CPU | Process peak RSS |
| --- | --- | --- | --- | --- | ---: | --- | ---: | ---: |
| NTV HD | Yes | HEVC / AAC | 1920×1080 / 30 | videotoolbox-copy | 2.644 s | No | 15.0% | 246 MiB |
| TBS News | Yes | HEVC / AAC | 1920×1080 / 30 | videotoolbox-copy | 3.791 s | No | 9.0% | 261 MiB |
| TBS HD | Yes | HEVC / AAC | 1920×1080 / 30 | videotoolbox-copy | 1.263 s | No | 18.8% | 279 MiB |

The three HLS samples opened sequentially in the app copied from the DMG. CoreAudio was active and libmpv reported no engine error. Physical audio output requires a listening check. Peak RSS is cumulative over the process.

The mounted app rendered synthetic HEVC with videotoolbox-copy in a 60.76-second observation with no buffering or engine error. LaunchServices reopened the installation copy and rendered synthetic H.264. An injected HTTP 404 recovered via a desktop reconnect and rendered synthetic HEVC. The bundle audit found 203 ARM64-compatible Mach-O binaries, a valid ad-hoc signature and no external non-system dylib install names. The DMG checksum verified.
