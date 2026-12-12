# VION

**Watch beyond.**

[![GitHub Releases에서 다운로드](https://img.shields.io/badge/GitHub-Download-2563EB?logo=github&logoColor=white)](https://github.com/Michael09011/VION/releases)
[![최신 안정판: v0.3.2](https://img.shields.io/badge/Latest-v0.3.2-15803D)](https://github.com/Michael09011/VION/releases/tag/v0.3.2)
![지원 플랫폼: macOS Apple Silicon ARM64](https://img.shields.io/badge/macOS-Apple%20Silicon%20ARM64-111827?logo=apple&logoColor=white)
![재생 엔진: libmpv 및 VideoToolbox](https://img.shields.io/badge/Playback-libmpv%20%2B%20VideoToolbox-374151)

VION은 Apple Silicon Mac을 위한 네이티브 IPTV 플레이어입니다. Qt 창에서 libmpv로 영상을 렌더링하고, 지원되는 스트림에는 VideoToolbox 하드웨어 디코딩을 사용합니다.

[버전별 변경 이력](CHANGELOG.md) · [프로젝트 라이선스 및 배포 안내](LICENSING.md) · [서드파티 고지](THIRD_PARTY_NOTICES.md)

## v0.3.2 주요 변경사항

- **재생 중 디코더 전환** · 상단 HW/SW 배지로 현재 채널 모드를 바꿉니다. 다음 채널은 설정의 기본 모드를 사용합니다.
- **끊김 복구** · 일부 일시적 재생 오류와 영상 프레임 정체를 감지해 최대 3회 자동 재연결합니다. HTTP 429는 대기 후 재시도하고, 식별된 HTTP 오류는 화면에 표시합니다.
- **즉시 적용 설정과 앱 내 업데이트** · 디코더와 언어 설정이 재시작 없이 적용됩니다. 새 안정판은 DMG를 받아 해시를 검증하고, 설치를 누르면 기존 앱을 교체할 수 있습니다.

정식 ARM64 DMG에서 합성 HEVC의 하드웨어·소프트웨어 디코딩과 하드웨어 오류 후 자동 폴백을 검증했습니다. 실제 방송의 HW→SW 전환과 재생 복구는 프리뷰에서 확인했습니다. 모든 채널의 지속 재생이나 실제 서버의 429 재시도까지 확인한 것은 아닙니다.

## IPTV 시청에 특화된 기능

범용 미디어 플레이어나 스트림 테스트 도구를 살펴보고 있다면, VION에서 채널 목록 관리부터 즐겨찾기, 편성표 확인, 재생까지 한 앱에서 이어서 할 수 있습니다.

- **플레이리스트 관리** · 로컬 M3U·JSON 파일과 원격 플레이리스트 URL을 등록하고, 목록별 또는 **전체 채널**에서 채널을 검색하거나 카테고리와 국가로 필터링할 수 있습니다.
- **통합 채널 즐겨찾기** · 여러 플레이리스트의 채널을 한곳에 모아 원본 목록 이름을 확인하고, 순서를 바꾸거나 바로 재생할 수 있습니다.
- **XMLTV 편성표** · XMLTV·XMLTV.GZ 파일이나 URL을 등록해 날짜별 편성표를 확인하고, 필요하면 채널을 수동으로 매핑하거나 편성표에서 바로 재생할 수 있습니다.
- **Apple Silicon 디코딩** · 자동, 하드웨어 전용, 소프트웨어 전용 모드를 선택할 수 있습니다. 자동 모드에서는 VideoToolbox 하드웨어 디코딩을 사용하고, 필요한 경우 libmpv가 소프트웨어 디코딩으로 전환합니다.

### 이전 버전 검증 기록: v0.3.0

- **검증한 스트림** · Linux 개발 환경에서 libmpv와 FFmpeg의 소프트웨어 디코딩으로 테스트용 HEVC MPEG-TS, H.264 HLS, H.264 DASH(fMP4), H.264 HTTP-FLV 및 AES-128로 암호화된 HLS의 영상 출력을 확인했습니다.
- **엔진과 앱의 지원 범위** · libmpv·FFmpeg의 포맷과 코덱 목록은 해당 라이브러리 빌드의 기능을 나타냅니다. v0.3.0 Apple Silicon 배포판의 포맷별 재생과 자동 전환은 별도 검증이 필요하며, SRT도 검증 범위에 포함되지 않았습니다.
- **DRM 제한** · VION에는 Widevine·FairPlay·PlayReady용 DRM 라이선스 연동이 없습니다. ClearKey, SAMPLE-AES, CENC, CBCS 재생은 미검증입니다. AES-128 HLS 검증은 테스트용 매니페스트의 키 URI를 사용한 재생에 한정됩니다.

자세한 내용은 [0.3.0 재생 검증 및 제한 사항](docs/playback-0.3.0.md)을 참고하세요.

## 설치

1. [최신 안정판 v0.3.2](https://github.com/Michael09011/VION/releases/tag/v0.3.2)에서 `VION-0.3.2-arm64.dmg`를 다운로드합니다.
2. DMG를 열고 `VION.app`을 **응용 프로그램** 폴더로 드래그합니다. 기존 버전이 실행 중이라면 먼저 종료한 뒤 교체합니다.

## 사용 방법

1. 사이드바에서 **플레이리스트 추가**를 선택합니다. 로컬 JSON·M3U 파일, 원격 플레이리스트 URL 또는 개별 HTTP(S) 스트림을 등록할 수 있습니다.
2. 플레이리스트를 선택한 뒤 채널을 검색하거나 카테고리와 국가로 필터링합니다. 채널을 두 번 클릭하면 재생되며, 별표 버튼으로 즐겨찾기에 추가할 수 있습니다. **즐겨찾기**에서는 여러 플레이리스트의 채널을 원본 목록 이름과 함께 볼 수 있습니다. 채널 우클릭 메뉴에서 즐겨찾기를 추가하거나 순서를 바꿀 수 있습니다. **전체 채널**에서는 등록한 목록을 한꺼번에 볼 수 있습니다.
3. **EPG 편성표 → EPG 소스**에서 XMLTV·XMLTV.GZ 파일이나 URL을 등록합니다. 편성표에서 날짜를 바꾸고, 프로그램 상세 정보를 보거나, 채널 매핑을 수동으로 설정할 수 있습니다. 프로그램을 두 번 클릭하거나 선택 후 Return을 누르면 해당 채널을 재생합니다.

플레이어 상단 버튼으로 사이드바와 채널 패널을 열고 닫을 수 있습니다. 좁은 창에서는 사이드바가 아이콘 위주로 표시됩니다. 채널 패널 구분선을 드래그하면 너비를 조절할 수 있으며, 전체 화면에서는 마우스를 움직이면 재생 컨트롤이 나타납니다.

## 업데이트와 데이터

**설정 → VION 정보 및 업데이트**에서 새 버전과 릴리스 노트를 확인하고, 공식 ARM64 DMG를 앱에서 다운로드할 수 있습니다. 다운로드 파일은 GitHub가 제공한 SHA-256으로 검증한 뒤 열 수 있으며, 앱의 **업데이트 설치** 버튼을 누르면 확인 후 앱을 종료·교체하고 이전 앱을 복구용으로 남깁니다. 설치 경로나 권한이 맞지 않으면 DMG로 직접 설치할 수 있습니다. 0.3.1 이하에서 0.3.2로 처음 올릴 때는 DMG로 직접 교체해야 합니다. 자동 확인 주기는 24시간이며 설정에서 끌 수 있습니다. 사전 릴리스는 옵션을 켰을 때 포함됩니다.

플레이리스트, 즐겨찾기, 시청 기록, EPG 및 설정은 `~/Library/Application Support/VION/VION/library.sqlite3`에 저장됩니다. 앱을 교체해도 같은 경로를 사용합니다. VION은 이전 환경설정을 처음 한 번만 가져옵니다.

**플레이리스트 관리**에서 전체 백업(`.vionbackup`)을 만들거나 복원할 수 있습니다. 병합은 기존 항목과 설정을 우선합니다. 전체 교체 전에는 현재 데이터를 백업합니다. 선택한 플레이리스트는 `.vionplaylist`로 내보낼 수 있고, 이 파일과 M3U·JSON 파일을 가져올 수 있습니다. 기존 로컬 플레이리스트 파일이 사라져도 백업에 저장된 채널 목록은 볼 수 있습니다. 원본 파일로 다시 새로고침하려면 플레이리스트 편집 화면에서 파일을 다시 지정하세요.

백업에서는 HTTP 요청 헤더, URL의 로그인 정보·쿼리·프래그먼트, 알려진 인증 경로를 제외합니다. 이 정보가 필요한 채널은 복원 뒤 소스 주소를 다시 지정해야 합니다. **설정 → 데이터 관리**에서 저장 경로를 확인하고 백업 폴더를 열 수 있습니다. 자동 백업을 켜면 앱 버전 변경, 데이터 이전, 플레이리스트 삭제 전에 백업을 만들고 최근 5개를 보존합니다.

## 라이선스

VION 본체는 **GNU GPL 버전 3 또는 이후 버전(GPL-3.0-or-later)** 으로 배포됩니다. [LICENSE 전문](LICENSE), [프로젝트 라이선스 및 배포 안내](LICENSING.md), [서드파티 고지](THIRD_PARTY_NOTICES.md)를 참고하세요.

## 개발 환경

ARM64 Python 3.11.0, Apple Command Line Tools, Homebrew ARM64 libmpv 0.42.0_1을 사용합니다. 소스에서 실행할 때 libmpv는 `/opt/homebrew/opt/mpv/lib/libmpv.dylib`에서 불러옵니다.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m vion.app
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

진단 모드에서는 실제 영상 출력 여부와 재생 엔진 상태를 확인할 수 있습니다. 비공개 플레이리스트는 저장소 밖에 두고 파일 경로를 전달하세요.

```sh
PYTHONPATH=src .venv/bin/python -m vion.app --probe --limit 4 --playlist /path/to/playlist.json
```

- [0.3.0 재생 검증 및 제한 사항](docs/playback-0.3.0.md)
- [ARM64 빌드 가이드](docs/build-macos.md)
- [0.2.2 업데이트 검증](docs/update-validation-0.2.2.md) 
- [변경 이력](CHANGELOG.md) · [개발 진행 기록](PROGRESS.md) · [서드파티 라이선스](THIRD_PARTY_NOTICES.md)
