# 유튜브 다운로더

유튜브 영상과 음원을 쉽게 받는 데스크톱 프로그램입니다. Windows · macOS · Linux에서 동작하고, [yt-dlp](https://github.com/yt-dlp/yt-dlp)를 사용합니다.

<p align="center">
  <a href="https://github.com/spareone1/YouTube-Downloader/releases/latest/download/ytd-windows-x64.zip"><img src="docs/buttons/windows.svg" alt="Windows 다운로드" height="52"></a>
  <a href="https://github.com/spareone1/YouTube-Downloader/releases/latest/download/ytd-macos-arm64.dmg"><img src="docs/buttons/macos.svg" alt="macOS 다운로드" height="52"></a>
  <a href="https://github.com/spareone1/YouTube-Downloader/releases/latest/download/ytd-linux-x86_64.AppImage"><img src="docs/buttons/linux.svg" alt="Linux 다운로드" height="52"></a>
</p>
<p align="center"><sub>버튼을 누르면 최신 버전이 바로 받아집니다. macOS판은 <b>Apple Silicon(M1 이후) 전용</b>입니다.<br>설치 방법과 첫 실행 경고 대처는 <a href="#설치">설치</a> 항목, 지난 버전과 변경 내역은 <a href="https://github.com/spareone1/YouTube-Downloader/releases">릴리스 목록</a>에 있습니다.</sub></p>

![메인 화면](docs/screenshot.png)

## 주요 기능

- **영상**: 최고 화질부터 360p까지, mp4(어디서나 재생) 또는 mkv. 자막·썸네일 넣기
- **음원**: mp3 · m4a · opus · flac · wav, 128~320kbps. 앨범 아트와 제목·아티스트 태그 자동 삽입
- **여러 개 한 번에**: URL을 여러 줄 붙여넣거나 `.txt` 파일을 불러오기·끌어다 놓기. 중복과 잘못된 줄은 알아서 걸러냄
- **재생목록·채널**: 목록에서 받을 영상만 골라서, 재생목록 이름 폴더에 번호를 붙여 저장
- **미리 보기**: 추가하자마자 제목·채널·길이·썸네일 표시. 볼 수 없는 영상은 미리 알려줌
- **동시 다운로드**(1~3개), 진행률·속도·남은 시간, 취소, 실패한 항목 다시 시도
- **이미 받은 영상 건너뛰기**: 같은 형식으로 받은 적 있는 영상은 다시 받지 않음 (mp4로 받은 영상을 mp3로 받는 건 가능)
- **이어서 받기**: 받는 도중 껐다 켜면 끝나지 않은 항목을 복원
- **로그인 쿠키**: 연령 제한·멤버십 영상은 브라우저(Chrome·Edge·Firefox·Safari·Whale 등) 또는 cookies.txt의 로그인 정보로 받기
- 라이트/다크 모드 자동, 마지막 설정과 창 크기 기억

## 설치

[최신 릴리스](https://github.com/spareone1/YouTube-Downloader/releases/latest)에서 운영체제에 맞는 파일을 받으세요. Python이나 ffmpeg를 따로 설치할 필요는 없습니다 (프로그램 안에 들어 있음).

| 운영체제 | 파일 | 실행 방법 |
|---|---|---|
| Windows 10/11 (64비트) | `ytd-windows-x64.zip` | 압축을 풀고 `ytd\ytd.exe` 실행 |
| macOS 11 이상 (Apple Silicon, M1 이후) | `ytd-macos-arm64.dmg` | 열어서 `YTDownloader`를 `Applications`로 끌어다 놓기 |
| Linux (x86_64) | `ytd-linux-x86_64.AppImage` | `chmod +x` 후 실행 |

> **Windows**: zip을 연 채로 `ytd.exe`를 바로 실행하면 첫 곡만 받아지고 그다음부터 "ffmpeg" 오류가 납니다. 반드시 **우클릭 → 모두 압축 풀기**로 푼 다음 실행하세요.

### 처음 실행할 때 경고가 뜨면

이 프로그램은 유료 개발자 인증서로 서명하지 않았기 때문에 처음 한 번 경고가 뜹니다.

- **macOS**: 한 번 실행해서 경고가 뜨면 **시스템 설정 → 개인정보 보호 및 보안**에서 아래쪽의 **그래도 열기**를 누르세요.
- **Windows**: "Windows의 PC 보호" 창에서 **추가 정보 → 실행**을 누르세요.
- **Linux**: AppImage가 실행되지 않으면 FUSE가 없는 경우입니다. `sudo apt install libfuse2`를 설치하거나, 함께 올라간 `.tar.gz`를 풀어서 `ytd/ytd`를 실행하세요.

## 사용법

1. 유튜브 주소를 붙여넣고 **목록에 추가**
2. **영상** / **음원**을 고르고 화질·포맷 선택
3. **다운로드 시작** — 기본 저장 위치는 `다운로드/ytd` 폴더입니다

- 대기열 항목을 **우클릭**하면 파일 열기, 파일 위치 열기, 다시 시도, URL 복사 등을 할 수 있습니다.
- 동시 다운로드 개수, 파일 이름 규칙, 자막 언어, 로그인 쿠키는 오른쪽 위 **설정**에서 바꿉니다.

## 문제가 생기면

- 문제를 알려 주실 때는 **설정** 창 아래에 보이는 버전을 함께 적어 주세요. (창 제목에도 버전이 있습니다)

- **갑자기 다운로드가 안 될 때**: 유튜브가 바뀌면 yt-dlp도 업데이트가 필요합니다. 새 버전의 프로그램을 받아 주세요.
- **"로그인이 필요한 영상입니다"**: 설정 → 로그인(쿠키)에서 브라우저를 고르고 **쿠키 확인**을 눌러 보세요. Windows의 Chrome·Edge는 브라우저를 완전히 닫아야 읽히는 경우가 많습니다.
- 실패한 항목에 마우스를 올리거나 더블클릭하면 자세한 원인을 볼 수 있습니다.

## 소스에서 실행하기 (개발자용)

Python 3.11 이상과 ffmpeg가 필요합니다.

```bash
git clone https://github.com/spareone1/YouTube-Downloader.git
cd YouTube-Downloader
python3 -m venv .venv
.venv/bin/pip install -e ".[gui,dev]"      # Windows: .venv\Scripts\pip

.venv/bin/ytd                               # GUI 실행
.venv/bin/pytest                            # 테스트 (네트워크 테스트는 pytest -m network)
```

### 배포 파일 만들기

```bash
.venv/bin/pip install -e ".[gui,dev,build]"
.venv/bin/python packaging/build.py         # ffmpeg·deno 받기 → 빌드 → 자체 점검 → dist/에 결과
```

`v`로 시작하는 태그(예: `v0.1.0`)를 푸시하면 GitHub Actions가 Windows·macOS·Linux 파일을 빌드해 초안 릴리스에 올립니다. 자세한 설계는 [project.md](project.md)에 있습니다.

## 주의

본인이 권리를 가졌거나 다운로드가 허용된 콘텐츠에만 사용하세요. 유튜브 이용약관과 저작권법을 지키는 것은 사용자의 책임입니다.

## 라이선스

[GPL-3.0-or-later](LICENSE). 자유롭게 쓰고 고치고 배포할 수 있으며, 고친 것을 배포할 때는 소스 코드도 같은 라이선스로 공개해야 합니다.

## 함께 쓰는 프로그램

자세한 버전·라이선스와 FFmpeg 소스 제공 안내는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있습니다. 배포 파일에는 `LICENSES/` 폴더로 들어 있고, 앱의 **설정 → 오픈소스 라이선스**에서도 열 수 있습니다.

| 이름 | 용도 | 라이선스 |
|---|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | 다운로드 엔진 | Unlicense |
| [FFmpeg](https://ffmpeg.org/) | 영상·음성 합치기, 음원 변환 | Windows·Linux판 LGPL, macOS판 GPL |
| [Deno](https://deno.com/) | 유튜브 서명 계산용 JavaScript 런타임 | MIT |
| [Qt for Python (PySide6)](https://doc.qt.io/qtforpython/) | 화면 | LGPL |
