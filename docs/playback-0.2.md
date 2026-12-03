# VION 0.2.0 validation · 2026-12-04 KST

## Apple Silicon bundle

Verified the ARM64 application and disk image on macOS 27.2 with Command Line Tools. The app includes a branded Retina icon, version 0.2.0, the Cocoa platform plugin, Python, Qt, libmpv, and Korean/Japanese Qt language catalogs. The audit verified 203 ARM64-compatible Mach-O binaries and the ad-hoc signature. The disk image passed its checksum, mounted with an Applications shortcut, and its copied app opened via LaunchServices. The build has no Developer ID notarization.

## HEVC regression sample

| Channel | Native video | Format | Decoder | CoreAudio process output | First frame |
| --- | --- | --- | --- | --- | ---: |
| NTV HD | Passed | HEVC/AAC · 1920×1080 · 30 fps | videotoolbox-copy | Active | 2.394 s |
| TBS News | Passed | HEVC/AAC · 1920×1080 · 30 fps | videotoolbox-copy | Active | 3.233 s |
| TBS HD | Passed | HEVC/AAC · 1920×1080 · 30 fps | videotoolbox-copy | Active | 1.487 s |

The copy installed from the DMG played these three HLS channels sequentially. The probe observed Qt framebuffer output, advancing audio and video clocks, and no buffering or engine error in the sample interval. Physical audible output requires a listening check on the host.

## Stability, fallback and UI

- The mounted app observed synthetic HEVC playback for 150.692 seconds. libmpv reported 150.334 seconds of video progress, 150.398 seconds of audio progress and active process CoreAudio output. No buffering or engine error was reported.
- A valid HEVC 12-bit 4:4:4 sample reported a VideoToolbox decoder error using the default decoder. It rendered visible frames with `hwdec-current=no` and active audio. Ordinary HEVC continued using `videotoolbox-copy`.
- Desktop playback recovered from an injected HTTP 404 with app-driven reconnect. Full-screen mouse movement restored the controls, which then hid on timeout while VideoToolbox playback continued.
- Twelve unit tests passed. The native desktop check captured English, Korean and Japanese at three logical window sizes, plus the empty state and the multi-channel EPG. Test screenshots show generated video and programme fixtures.
- Multi-hour playback and a second physical Mac remain outside this verification run. See `PROGRESS.md`.
