# 오픈소스 고지 (Third-party notices)

배포 파일(zip · dmg · AppImage)에는 아래 소프트웨어가 함께 들어 있습니다. 실제로 들어간 버전·빌드 설정과 라이선스 원문은 배포 파일의 `LICENSES/` 폴더(앱 안에서는 **설정 → 오픈소스 라이선스**)에 있습니다. 이 파일은 빌드할 때 [packaging/notices.py](packaging/notices.py)가 만듭니다.

## FFmpeg (ffmpeg, ffprobe)

| 배포 파일 | 빌드 | 라이선스 |
|---|---|---|
| macOS | [martin-riedl.de](https://ffmpeg.martin-riedl.de/) 정적 빌드 ([빌드 스크립트](https://git.martin-riedl.de/ffmpeg/build-script)) | GPL-3.0-or-later |
| Windows · Linux | [FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) LGPL 정적 빌드 | LGPL-3.0-or-later |

FFmpeg는 이 프로그램과 별도의 실행 파일로 들어 있고, 프로그램은 이를 실행만 합니다.

**소스 코드 제공**: 각 릴리스에 동봉한 FFmpeg와 같은 버전의 소스(`ffmpeg-<버전>-source.tar.*`)를 함께 첨부합니다. 함께 정적 링크된 라이브러리와 빌드 방법은 위 빌드 스크립트 저장소에 있습니다. 첨부 파일을 구할 수 없으면 [이슈](https://github.com/spareone1/YouTube-Downloader/issues)로 요청해 주세요. 해당 버전을 배포한 날부터 3년 동안 대응하는 소스 코드 전체를 제공합니다.

## 그 밖의 구성 요소

| 이름 | 라이선스 | 소스 |
|---|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp), yt-dlp-ejs | Unlicense (ejs: Unlicense · MIT · ISC) | GitHub |
| [Deno](https://deno.com/) | MIT | https://github.com/denoland/deno |
| [Qt](https://www.qt.io/) · [Qt for Python (PySide6, shiboken6)](https://doc.qt.io/qtforpython/) | LGPL-3.0 | https://download.qt.io/official_releases/QtForPython/ |
| [Python](https://www.python.org/) | PSF License | https://www.python.org/downloads/source/ |
| mutagen | GPL-2.0-or-later | https://github.com/quodlibet/mutagen |
| requests · urllib3 · certifi · idna · charset-normalizer · websockets · brotli · pycryptodomex · platformdirs · typing_extensions | Apache-2.0 / MIT / MPL-2.0 / BSD 등 | 각 패키지의 PyPI 페이지 |

Qt 라이브러리는 프로그램 폴더 안에 별도 파일로 들어 있어, 같은 버전의 다른 빌드로 바꿔 쓸 수 있습니다.

GPL·LGPL 원문: [licenses/GPL-3.0.txt](licenses/GPL-3.0.txt), [licenses/LGPL-3.0.txt](licenses/LGPL-3.0.txt)
