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
