# 프로젝트 라이선스 및 배포 안내

## VION 본체 소스 코드

VION 자체 소스 코드는 Free Software Foundation이 발행한 **GNU General Public License 버전 3 또는 (사용자의 선택에 따라) 그 이후 버전**에 따라 사용·수정·재배포할 수 있습니다. SPDX 식별자는 `GPL-3.0-or-later`입니다. 적용 조건은 [LICENSE](LICENSE)의 GNU GPLv3 전문을 참고하세요. VION은 상품성 또는 특정 목적에의 적합성에 대한 묵시적 보증을 포함하여 어떠한 보증도 없이 제공됩니다.

## 외부 구성 요소와 DMG

VION은 libmpv, FFmpeg, Qt for Python 등 외부 구성 요소를 사용합니다. 각 구성 요소에는 해당 프로젝트 및 배포 빌드에 적용되는 자체 라이선스가 있습니다. VION 본체의 라이선스 상태는 외부 구성 요소의 라이선스를 변경하지 않습니다.

- [외부 구성 요소와 라이선스 고지](THIRD_PARTY_NOTICES.md)
- [ARM64 빌드 및 검증 방법](docs/build-macos.md)
- [FFmpeg 라이선스·배포 안내](https://ffmpeg.org/legal.html)

DMG의 구성 요소 목록과 고지는 배포 조건 검토에 사용하는 자료입니다. 이 문서는 해당 바이너리의 대응 소스 제공, 고지, 재링크 등 필요한 의무가 모두 충족되었다는 확인을 의미하지 않습니다.

신규 태그에서 macOS DMG가 자동으로 공개되는 절차는 별도 배포 검증이 완료되기 전까지 중단합니다. CI는 DMG를 러너 안에서만 검증하고 의존성 목록·검증용 해시·VION 본체 소스 ZIP만 업로드합니다. 이 자료는 의존성의 대응 소스를 대체하지 않습니다. 기존 릴리즈에 필요한 자료를 복원하는 절차와 재개 기준은 [macOS 배포 검토](docs/macos-release-source.md)를 참고하세요.
