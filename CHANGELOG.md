# Changelog

## 0.3.1

- 앱 교체 후에도 플레이리스트와 환경설정을 같은 macOS 사용자 프로필에서 유지합니다.
- 플레이리스트 관리에서 전체 백업, 병합·교체 복원, 플레이리스트 내보내기·가져오기를 지원합니다.
- 프로필 변경과 플레이리스트 삭제 전에 자동 백업을 만들고 최근 5개를 보존합니다.
- 플레이리스트 즐겨찾기와 채널별 화면 비율 및 트랙 선택을 저장합니다.

## 0.3.0 (development)

- Browse and reorder individual channel favorites across playlists. Keep existing favorites when a refresh changes a stream URL and the playlist contains a unique matching station ID.
- Accept allowlisted IPTV request headers in URL options and Kodi stream headers.
- Select automatic, hardware-only or software-only decoding and copy playback diagnostics.
- Retry selected transient HTTP errors and timeouts with bounded backoff.

## 0.2.3

- 전체화면에서 영상 영역을 화면 끝까지 확장하고 남는 영역을 검은색으로 표시합니다.
- 재생 컨트롤을 영상 위에 표시하고, 마우스를 움직이지 않으면 컨트롤과 커서를 3초 후 숨깁니다.
- ESC로 전체화면을 닫으면 기존 창 크기, 패널과 여백을 복원합니다.

## 0.2.2

- Added VION About and update controls to Settings and the macOS menu bar.
- Added asynchronous GitHub release checks, a 24-hour automatic schedule, cached results, opt-in previews, and official release and ARM64 DMG links.
- Unified version and build metadata across Python, the interface and the macOS bundle. Distribution images use the version and architecture in their filenames.
- Added a reproducible SHA-256 artifact and verified playlist, EPG, playback settings and window geometry across an app replacement.

## 0.2.1

- Added playlist-scoped navigation and an inline editor with a dedicated playlist management page.
- Extended JSON and M3U compatibility, including optional fields, source-relative URLs and per-channel playback headers.
- Preserved existing playlist data and showed actionable refresh errors without discarding cached channels.
- Improved native stream compatibility using file-local User-Agent, Referer and Origin while preserving the existing render and decoder paths.

## 0.2.0

- Redesigned the desktop player with an adjustable channel browser, adaptive sidebar, programme-aware channel rows, branded states and native SVG icon controls.
- Added a scrollable multi-channel EPG timeline, source statistics, mapping diagnostics and expanded Korean/Japanese localization.
- Added process-level CoreAudio output and decoder fallback observations to the playback probe.
- Added a branded icon and version metadata to the ARM64 app bundle.

## 0.1.0 Alpha

- Added a native macOS player using PySide6 and the libmpv OpenGL Render API with VideoToolbox diagnostics.
- Added persistent local/remote JSON and M3U sources, direct streams, category and country filters, favorites, and recent viewing.
- Added XMLTV sources, priority and manual matching, dated schedules, and current/next programme details.
- Added theme and decoder settings, playback diagnostics, reconnect backoff, mini-player, and a bounded optional logo cache.
- Added repeatable tests and a local ARM64 app and DMG build.
