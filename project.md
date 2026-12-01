유튜브 영상 다운로더

프로젝트 상세: yt-dlp를 이용하여 유튜브 영상 다운로드 및 음원 추출

---

# 1. 목표와 범위

- 개인용 데스크톱 프로그램. URL을 붙여넣고 버튼을 누르면 **영상(mp4)** 또는 **음원(mp3 등)** 으로 저장한다.
- 받는 단위는 세 가지다: **영상 1개**, **재생목록**, **영상 URL 목록**(여러 URL을 한 번에 입력해 전부 받기).
- **Windows, macOS, Linux에서 똑같이 동작**해야 한다.
- 형태는 **데스크톱 앱**으로 정한다 (웹 서비스 아님). 다운로드는 사용자 PC에서 사용자 인터넷으로 일어난다.
- 사용자는 **GUI**만 써도 모든 기능을 쓸 수 있어야 한다. 터미널 지식이 필요 없다.
- 최종 사용자는 Python을 설치하지 않는다. **실행 파일(Windows `.exe`, macOS `.app`, Linux `AppImage`)** 로 배포한다.
- 다운로드 로직은 yt-dlp **파이썬 라이브러리 API**(`yt_dlp.YoutubeDL`)를 사용한다. 진행률과 취소, 오류를 직접 다루기 위해서다.
- 범위 밖: DRM 콘텐츠, 라이브 스트림 실시간 녹화, 웹 서비스 형태, Linux ARM(라즈베리파이 등)용 빌드.
- 저작권: 본인이 권리를 갖거나 다운로드가 허용된 콘텐츠에만 사용한다.

# 2. 기술 선택

| 항목 | 선택 | 이유 |
|---|---|---|
| 언어 | Python 3.11+ | yt-dlp가 파이썬 라이브러리 |
| GUI | **PySide6 (Qt)** | Windows·macOS·Linux 모두 자연스러운 모양, 표·진행 막대·스레드 지원이 충실, 무료(LGPL) |
| 다운로드 | `yt-dlp` | |
| 변환 | `ffmpeg` (**프로그램에 동봉**) | 영상+음성 병합, 음원 변환, 썸네일 삽입. 사용자가 따로 설치하지 않게 한다 |
| 경로/설정 위치 | `platformdirs` | OS별 표준 설정 폴더를 알아서 고른다 |
| 패키징 | `PyInstaller` (+ Linux는 `appimagetool`) | `.exe` / `.app` / `AppImage` 생성 |
| 빌드 자동화 | GitHub Actions (windows-latest, macos-latest, ubuntu-22.04) | PyInstaller는 교차 빌드가 안 되므로 각 OS에서 빌드해야 한다. Linux는 오래된 배포판에서도 돌도록 일부러 22.04에서 빌드한다(glibc 호환) |
| 테스트 | `pytest`, `pytest-qt` | |

검토했다가 뺀 것: Tkinter(모양이 낡고 표/진행 표시가 불편), 웹 UI(브라우저를 띄우는 방식이라 "프로그램" 느낌이 약하고 구조가 복잡해짐).

# 3. 화면 설계

## 3.1 메인 창

```
┌──────────────────────────────────────────────────────────────┐
│ 유튜브 다운로더                                    [⚙ 설정] │
├──────────────────────────────────────────────────────────────┤
│ URL (한 줄에 하나 · 영상/재생목록 섞어도 됨)                  │
│ ┌──────────────────────────────────────────────────────────┐ │
│ │ https://youtu.be/aaaa                                    │ │
│ │ https://www.youtube.com/watch?v=bbbb                     │ │
│ │ https://www.youtube.com/playlist?list=cccc               │ │
│ └──────────────────────────────────────────────────────────┘ │
│ 3개 인식됨 · 중복 0 · 잘못된 줄 0                              │
│ [목록에 추가]  [파일에서 불러오기…]  [입력 지우기]             │
│                                                              │
│ 형식  (●) 영상   ( ) 음원                                     │
│ 영상: 화질 [최고 ▼]  컨테이너 [mp4 ▼]  □ 자막  □ 썸네일 삽입  │
│ 음원: 포맷 [mp3 ▼]   음질 [192kbps ▼]  ☑ 앨범 아트 삽입      │
│                                                              │
│ 저장 위치 [ C:\Users\me\Downloads\ytd        ] [찾아보기]    │
├──────────────────────────────────────────────────────────────┤
│ 대기열                                                        │
│ ┌────┬──────────────────────┬──────┬──────────────┬───────┐ │
│ │썸네일│ 제목                  │ 형식  │ 진행           │ 상태   │ │
│ ├────┼──────────────────────┼──────┼──────────────┼───────┤ │
│ │ ▣  │ 노래 제목 A           │ mp3  │ ███████░ 82% │ 받는 중 │ │
│ │ ▣  │ 영상 제목 B           │ 1080p│ ░░░░░░░░  0% │ 대기   │ │
│ │ ▣  │ 영상 제목 C           │ 720p │ ████████100% │ 완료   │ │
│ └────┴──────────────────────┴──────┴──────────────┴───────┘ │
│ [다운로드 시작]  [선택 취소]  [완료 항목 지우기]  [폴더 열기] │
└──────────────────────────────────────────────────────────────┘
```

- **목록에 추가**를 누르면 각 URL의 정보를 먼저 가져와(다운로드 없이) 대기열에 제목·썸네일·길이를 보여준다.
- 대기열의 각 항목은 추가할 당시의 형식/화질 설정을 기억한다(항목마다 다르게 받을 수 있음).
- 항목을 우클릭하면 `다시 시도`, `제거`, `파일 위치 열기`, `URL 복사` 메뉴가 나온다.
- 진행 칸에는 퍼센트·속도·남은 시간을 표시한다.
- 오류가 나면 상태 칸에 `실패`를 표시하고, 마우스를 올리면 이해하기 쉬운 오류 메시지를 보여준다.

## 3.2 영상 URL 목록 입력
여러 영상의 URL을 한 번에 넣고, 그 영상들을 전부 받는 기능이다.

**입력 방법**
- 입력 칸에 여러 줄을 붙여넣는다 (한 줄에 URL 하나).
- `파일에서 불러오기…`를 눌러 `.txt` 파일을 고른다. `.txt` 파일을 창에 끌어다 놓아도 된다.
- 한 줄에 URL이 여러 개 있어도(공백·쉼표로 구분) 모두 뽑아낸다.

**입력 정리 규칙** (입력하는 동안 바로 아래 줄에 "N개 인식됨 · 중복 N · 잘못된 줄 N"을 표시)
- 빈 줄과 `#`으로 시작하는 줄(메모)은 무시한다.
- 앞뒤 공백, 따옴표, `<>`를 떼어낸다.
- 같은 영상은 하나로 합친다. 영상 ID로 비교하므로 `youtu.be/ID`, `watch?v=ID&t=30s`, `shorts/ID`, `m.youtube.com`이 섞여도 중복으로 인식한다.
- 이미 대기열에 **같은 형식으로** 있는 영상도 중복으로 보고 다시 넣지 않는다. 같은 영상이라도 형식이 다르면(mp4와 mp3, 1080p와 720p) 별개로 넣을 수 있다.
- `watch?v=ID&list=...`처럼 영상+재생목록이 함께 있는 URL은 **영상 1개**로 처리한다 (설정에서 바꿀 수 있음).
- 유튜브 URL이 아닌 줄은 "잘못된 줄"로 세고, `자세히`를 누르면 해당 줄 번호와 내용을 보여준다. 나머지는 정상적으로 추가한다.
- 재생목록 URL이 섞여 있으면 3.3의 재생목록 선택 창을 차례로 띄운다.
- 채널 URL(`/@이름`)은 `/videos` 탭으로 바꿔서 영상 목록을 가져온다.

**추가와 다운로드**
- 목록의 모든 항목에는 현재 선택된 형식/화질이 똑같이 적용된다. 추가한 뒤에 대기열에서 여러 항목을 골라 형식을 한꺼번에 바꿀 수 있다.
- 정보 가져오기는 동시에 최대 4개까지 진행한다. 정보를 못 가져온 항목(비공개·삭제 등)은 `실패`로 표시하고 나머지를 계속 진행한다.
- 항목이 많으면(예: 50개 이상) 추가 전에 "N개를 추가할까요?"라고 확인한다.

**끝났을 때**
- 요약 창: "총 N개 · 완료 N · 건너뜀(이미 받음) N · 실패 N"
- `실패한 항목 다시 시도`, `실패 목록 복사`(URL만 줄 단위로 복사), `실패 목록 .txt로 저장` 버튼을 제공한다.
- 목록을 처리하는 도중에 앱을 껐다 켜면, 끝나지 않은 항목을 대기열에 복원할지 묻는다.

## 3.3 재생목록 선택 창
재생목록 URL을 추가하면 항목 목록을 체크박스로 보여준다. `전체 선택 / 전체 해제`를 눌러서 받을 것만 고른다.
- 제목 검색으로 걸러서 고를 수 있다 (전체 선택/해제는 보이는 항목에만 적용).
- 비공개·삭제된 항목은 기본으로 해제한다.
- `재생목록 이름으로 폴더를 만들고 번호 붙이기`(기본 켬): `<저장 위치>/<재생목록 제목>/004 - 제목.mp3`
- 고른 영상은 대기열에서 각각 한 항목이 된다. `건너뛰기`를 누르면 재생목록 항목을 대기열에서 뺀다.
- 재생목록 항목 자체는 다운로드하지 않는다 (선택 창을 거쳐야 함).

## 3.4 설정 창 (메인 화면 오른쪽 위 `⚙ 설정`, 단축키 Ctrl+, / ⌘,)
- **다운로드**: 동시 다운로드 수 (1~3, 기본 2) · 이미 받은 영상 건너뛰기 (기본 켬) · 파일 이름 `제목` / `제목 [영상ID]` · `watch?v=…&list=…` 주소를 영상 1개로 받기 (기본 켬, 끄면 재생목록 선택 창)
- **자막**: 언어 (쉼표 구분, 기본 `ko,en`) · 자동 생성 자막 포함. 메인 화면 체크박스 이름에 현재 언어가 표시된다.
- **로그인 쿠키**: `사용 안 함` / `브라우저에서 가져오기` (OS별 목록: macOS는 Safari·Whale 포함, Windows는 Edge·Whale 등) / `cookies.txt 파일`. `쿠키 확인` 버튼으로 YouTube 쿠키가 실제로 읽히는지, 로그인 상태인지 미리 확인한다. 쿠키는 다운로드와 정보 조회 모두에 쓴다.
- `기본값으로` 버튼.
- 저장하면 즉시 반영된다 (받는 중인 항목은 그대로, 이후 항목부터).

**메인 화면 값은 설정 창에 따로 두지 않고 마지막으로 쓴 값을 기억한다**: 영상/음원, 화질·컨테이너·자막·썸네일, 음원 포맷·음질·앨범 아트, 저장 위치, 재생목록 창의 "폴더 만들기" 선택, 창 크기·위치. 종료할 때 `<설정 폴더>/settings.json`에 저장한다. 파일이 깨졌거나 값이 범위를 벗어나면 기본값을 쓴다.

언어: 한국어만 (영어 UI는 M7).

# 4. 기능 명세 (다운로드 엔진)

## 4.1 영상
- 화질: `최고`, `2160p`, `1440p`, `1080p`, `720p`, `480p`, `360p`. 고른 화질이 없으면 그보다 낮은 것 중 최고로 받는다.
- 포맷 문자열 예 (1080p, mp4):
  `bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b[height<=1080]`
  + `merge_output_format: mp4`
- **mp4 = 호환성 우선**: 같은 해상도면 H.264/AAC를 고른다 (`format_sort: res, vcodec:h264, acodec:aac`). AV1은 구형 PC 기본 플레이어에서 재생되지 않기 때문. H.264가 없는 1440p/4K는 VP9/AV1로 받는다.
- **mkv = 화질/용량 우선**: 코덱 제한 없이 최신 코덱(AV1/VP9) 허용.
- 자막: 한국어·영어, 자동 생성 자막 포함 여부

## 4.2 음원
- 포맷: `mp3`(기본), `m4a`, `opus`, `flac`, `wav` / 음질: `128`, `192`(기본), `320`kbps
- `format: ba/b` → `FFmpegExtractAudio` → `EmbedThumbnail` → `FFmpegMetadata`

## 4.3 공통
- 동시 다운로드: 작업 큐 + 설정한 개수만큼 작업 스레드
- **취소**: progress hook 안에서 취소 플래그를 확인해 예외를 던져 중단하고, 남은 `.part` 파일을 지운다
- 중복 방지: `download_archive` 사용. **형식별로 기록 파일을 나눈다** (`<설정 폴더>/archive/video-mp4-best.txt`, `audio-mp3-192.txt` …). mp4로 받은 영상도 mp3로는 받을 수 있게 하기 위함. 자막·썸네일 여부는 구분하지 않는다.
- 재시도: `retries: 5`, `fragment_retries: 5`
- 오류 메시지 변환: 흔한 yt-dlp 오류를 사용자용 문장으로 바꾼다
  - 비공개/삭제됨 → "영상을 볼 수 없습니다 (비공개 또는 삭제)"
  - 연령 제한/로그인 필요 → "로그인이 필요한 영상입니다. 설정에서 쿠키를 지정하세요"
  - 네트워크 → "인터넷 연결을 확인하세요"

# 5. Windows / macOS / Linux 호환 설계

| 문제 | 대응 |
|---|---|
| 경로 구분자, 드라이브 문자 | 모든 경로를 `pathlib.Path`로 다룬다. 문자열로 직접 합치지 않는다 |
| 파일명 금지 문자 (Windows: `< > : " / \ \| ? *`, 끝의 공백/마침표, `CON`·`NUL` 같은 예약어) | yt-dlp 옵션 `windowsfilenames: True`를 **두 OS 모두에서** 켠다 (같은 이름 규칙 유지). 한글은 그대로 둔다 |
| Windows 경로 길이 260자 제한 | 제목을 최대 150자로 자르는 템플릿 `%(title).150B` 사용 |
| 기본 저장 위치 | `platformdirs.user_downloads_dir()` + `/ytd` (core가 Qt에 의존하지 않도록). 한국어 Linux는 다운로드 폴더가 `~/다운로드`인 경우가 많아서 `~/Downloads`를 직접 쓰지 않는다 (XDG 사용자 폴더 설정을 따름) |
| 설정·기록 파일 위치 | `platformdirs.user_config_dir("ytd")` → Windows `%APPDATA%\ytd`, macOS `~/Library/Application Support/ytd`, Linux `~/.config/ytd` |
| ffmpeg | OS별 정적 빌드를 앱에 동봉하고, yt-dlp 옵션 `ffmpeg_location`으로 그 경로를 지정한다. Linux에서 동봉본을 못 찾으면 시스템 `ffmpeg`를 쓴다 |
| "폴더 열기" | Windows `os.startfile`, macOS `open`, Linux `xdg-open` |
| "파일 위치 열기"(파일 선택된 상태로) | Windows `explorer /select,`, macOS `open -R`, Linux는 D-Bus `org.freedesktop.FileManager1.ShowItems` → 안 되면 폴더만 열기 |
| 대소문자 구분 파일 시스템 (Linux) | 중복 검사·archive 비교는 영상 ID로 하고 파일명으로 하지 않는다 |
| Linux Qt 실행 의존성 | Qt 6.5+는 X11에서 `libxcb-cursor0`가 필요 → AppImage에 포함. Wayland·X11 둘 다 테스트 |
| AppImage 실행에 FUSE 필요 (Ubuntu 22.04+는 `libfuse2`가 기본 미설치) | 실패 시 안내 문구 제공 + FUSE 없이 쓰는 `tar.gz` 판도 함께 배포 |
| Linux 브라우저 쿠키 | Chrome 계열은 키링(GNOME Keyring/KWallet) 접근이 필요해 실패할 수 있음, Flatpak/Snap으로 설치한 브라우저는 프로필 경로가 다름 → Firefox 또는 cookies.txt를 권장하는 안내 |
| Windows에서 Chrome/Edge 쿠키 읽기 실패 (실행 중 DB 잠김, 최신 Chrome 쿠키 암호화) | 실패하면 "브라우저를 닫고 다시 시도하거나 Firefox / cookies.txt를 사용하세요"라고 안내 |
| 콘솔 창이 같이 뜨는 문제 (Windows) | PyInstaller `--windowed`, ffmpeg 하위 프로세스 실행 시 `CREATE_NO_WINDOW` |
| 화면 배율(HiDPI) | Qt6 기본 지원. 아이콘은 SVG 또는 고해상도 PNG |
| macOS 실행 차단(Gatekeeper) | 개인용이면 "우클릭 → 열기"로 안내. 배포 범위가 넓어지면 서명·공증 검토 |

# 6. 프로젝트 구조

```
yt_downloader/
├── pyproject.toml
├── project.md
├── src/ytd/
│   ├── __main__.py          # 진입점: GUI 실행
│   ├── core/                # GUI에 의존하지 않는 부분
│   │   ├── options.py       # 사용자 선택 → yt-dlp 옵션 dict (순수 함수)
│   │   ├── url_list.py      # URL 목록 파싱: 추출·정규화·중복 제거·잘못된 줄 보고 (순수 함수)
│   │   ├── queue_store.py   # 미완료 대기열 저장/복원 (JSON)
│   │   ├── engine.py        # YoutubeDL 실행, 정보 조회, 취소
│   │   ├── errors.py        # yt-dlp 오류 → 사용자용 메시지
│   │   ├── paths.py         # 저장/설정 경로, ffmpeg 위치 찾기
│   │   └── settings.py      # 설정 로드/저장 (JSON)
│   ├── gui/
│   │   ├── main_window.py
│   │   ├── queue_model.py   # 대기열 표 모델 (QAbstractTableModel)
│   │   ├── workers.py       # QThreadPool 작업, 진행률 시그널
│   │   ├── playlist_dialog.py
│   │   └── settings_dialog.py
├── assets/                  # 아이콘 (.ico / .icns / .png), Linux용 ytd.desktop
├── vendor/ffmpeg/{win,mac,linux}/ # 빌드 시 받아서 넣음 (저장소에는 커밋하지 않음)
├── packaging/               # fetch_vendor.py, ytd.spec, build.py, make_icon.py, linux/ytd.desktop
├── .github/workflows/build.yml
└── tests/
    ├── test_options.py
    ├── test_url_list.py     # 여러 URL 형태, 중복, 잘못된 줄, 메모 줄
    ├── test_errors.py
    ├── test_paths.py        # Windows 파일명 규칙 등
    └── test_queue_model.py  # pytest-qt
```

원칙
- `core`는 Qt를 import하지 않는다 → 네트워크·GUI 없이 단위 테스트할 수 있다.
- 다운로드는 반드시 작업 스레드에서 실행하고, 화면 갱신은 시그널로만 한다 (화면 멈춤 방지).

# 7. 배포

## 7.1 빌드 방법
```bash
pip install -e ".[gui,dev,build]"
python packaging/build.py            # 도구 받기 → PyInstaller → 자체 점검 → 압축
python packaging/build.py --network  # 자체 점검에서 실제 다운로드까지 확인
```
| OS | 결과 (dist/) |
|---|---|
| Windows | `ytd-windows-x64.zip` (폴더 방식, 안에 `ytd.exe`) — `--onefile`은 실행이 느리고 백신 오탐이 잦아 쓰지 않음 |
| macOS | `ytd-macos-arm64.dmg` (`YTDownloader.app`, 화면 이름 "유튜브 다운로더") |
| Linux | `ytd-linux-x86_64.AppImage` + FUSE 없는 환경용 `….tar.gz` |

파일 구성: `packaging/fetch_vendor.py`(도구 받기), `packaging/ytd.spec`(PyInstaller), `packaging/build.py`(전체 빌드), `packaging/make_icon.py`(아이콘 생성 → `assets/icon.png`), `.github/workflows/build.yml`(CI).

파일 이름에는 버전을 넣지 않는다 → README 버튼이 `releases/latest/download/<이름>`으로 최신 버전을 바로 받는다. 버전은 릴리스 제목, 앱 창 제목, 설정 창에서 확인한다.

## 7.2 동봉하는 도구 (`vendor/<종류>/<win|mac|linux>/`, 저장소에는 넣지 않음)
- **ffmpeg·ffprobe** (필수): Windows/Linux는 FFmpeg-Builds(BtbN)의 **LGPL** 정적 빌드 — 영상 인코딩을 하지 않으므로 충분하고 mp3(lame)는 포함. macOS는 martin-riedl.de 정적 빌드 (GPL). Finder에서 연 앱은 터미널 PATH(`/opt/homebrew/bin`)를 못 보므로 동봉이 꼭 필요하다 (실제 확인함).
- **deno** (기본 동봉, `--no-deno`로 뺄 수 있음, 약 +40MB 압축): 2026-11 기준 JS 런타임 없이도 다운로드는 되지만 yt-dlp가 "deprecated"라고 경고하므로, 유튜브 변경에 대비해 넣는다. 동봉본이 없으면 시스템의 deno·node·bun을 찾는다.
- 크기: macOS 앱 본체 93MB + ffmpeg·ffprobe 134MB + deno 82MB → dmg 147MB (압축). 쓰지 않는 Qt 모듈(PDF·QML·Quick)은 빌드에서 뺀다.
- 확인한 버전 (2026-11-30): ffmpeg 9.1 (martin-riedl, mp3·opus·flac·aac 인코더 포함, 시스템 라이브러리 외 의존성 없음), deno 2.9.8.

## 7.2.1 오픈소스 고지 (packaging/notices.py)
빌드 때 `build/licenses/`에 모아 앱 안(`licenses/`)과 배포 파일 옆(`LICENSES/`)에 넣는다.
- `THIRD_PARTY_NOTICES.txt`: 실제 동봉한 FFmpeg 버전·빌드 설정(`ffmpeg -version`)·라이선스(`ffmpeg -L`), deno·Python·파이썬 패키지 목록
- GPL-3.0 / LGPL-3.0 원문(저장소 `licenses/`), Deno MIT, 파이썬 패키지별 license 파일
- **FFmpeg 소스**: 동봉한 빌드와 같은 버전의 소스(`dist/ffmpeg-<버전>-source.*`)를 받아 릴리스에 첨부. 빌드 버전이 git 커밋이면 그 커밋의 소스, 릴리스 버전이면 ffmpeg.org 배포본.
- 앱의 설정 창 `오픈소스 라이선스` 버튼으로 연다.
- 이 프로젝트의 라이선스는 **GPL-3.0-or-later** (`LICENSE`). 앱 안에 함께 묶이는 mutagen(GPL-2.0-or-later), macOS판 FFmpeg(GPL-3.0)과 맞추기 위해 정했다.

## 7.3 자체 점검
`ytd --selftest [--offline] [--out 결과.txt]` — ffmpeg·ffprobe·JS 런타임·GUI 창 생성(+네트워크: 정보 조회, mp3 다운로드)을 확인한다. 빌드 스크립트와 CI가 빌드 직후 실행하며, 실패하면 빌드 실패.

## 7.4 CI (GitHub Actions)
`v*` 태그를 푸시하면 windows-latest · macos-14(Apple Silicon) · ubuntu-22.04에서 테스트 → 빌드 → 자체 점검(오프라인) → **초안(draft) 릴리스**에 3개 OS 파일 첨부. CI에서는 데이터센터 IP를 유튜브가 막는 경우가 많아 네트워크 점검은 하지 않는다.

## 7.5 남은 문제
- **yt-dlp 버전 고정**: 실행 파일 안에 yt-dlp가 고정되므로 유튜브가 바뀌면 다시 빌드해야 한다 → M7에서 업데이트 알림.
- **서명 안 됨**: macOS는 처음 실행 시 "확인되지 않은 개발자" 경고 → 우클릭 > 열기. Windows는 SmartScreen 경고 → "추가 정보 > 실행". 널리 배포하려면 서명·공증 필요.

# 8. 개발 단계

| 단계 | 내용 | 완료 기준 |
|---|---|---|
| M1 ✅ (macOS 확인) | 골격, `core/options`·`engine`, ffmpeg 찾기, 영상/음원 다운로드 (개발용 CLI는 이후 삭제 — GUI 전용) | mac·Windows·Linux 모두 mp4, mp3 생성 |
| M2 ✅ (macOS 확인) | 메인 창: URL 입력, 형식 선택, 저장 위치, 대기열 1개 순차 다운로드 + 진행 막대. (URL 목록 파싱·txt 불러오기·드래그 앤 드롭은 이 단계에서 미리 구현) | 다운로드 중 화면이 멈추지 않음 |
| M3 ✅ (macOS 확인) | 정보 미리 가져오기(제목·썸네일), 취소, 오류 메시지, 우클릭 메뉴, 폴더 열기 | 취소 시 잔여 파일 없음 |
| M4 ✅ (macOS 확인) | **영상 URL 목록 입력**(붙여넣기·txt 불러오기·중복 제거·완료 요약·실패 재시도), 재생목록 선택 창, 동시 다운로드, 중복 건너뛰기 | URL 30개 목록(중복·잘못된 줄 섞음) 정상 처리, 20개짜리 재생목록 정상 처리 |
| M5 ✅ (macOS 확인) | 설정 창·저장, 쿠키 옵션, 자막 | 재실행 시 설정 유지 |
| M6 ✅ (2026-11-30 v0.1.0 공개: CI 3개 OS 빌드·자체 점검 통과, macOS는 실제 다운로드까지 확인 / Windows·Linux 실제 PC 실행은 미확인) | PyInstaller 패키징(+AppImage), ffmpeg 동봉, GitHub Actions 3개 OS 빌드 | Python 없는 Windows PC, 깨끗한 Ubuntu에서 실행 |
| v0.1.1 ✅ (2026-12-01) | Windows 실사용 피드백 반영: zip 안에서 실행 시 경고, ffmpeg 사라짐/일시 실패 대응, Windows 경로 260자 한도에 맞춰 파일 이름 자르기, 중복 실행 방지(기존 창 앞으로) | Windows에서 압축 푼 뒤 여러 곡 연속 받기 |
| M7 | 업데이트 확인, 다크 모드, 영어 UI (선택) | — |

# 9. 테스트 체크리스트 (각 OS에서)

- [ ] 한글·이모지·특수문자(`? : / "`)가 들어간 제목 → 파일명 정상
- [ ] 매우 긴 제목 → Windows에서 저장 성공
- [ ] 저장 경로에 한글·공백 포함
- [ ] 1080p 지정했는데 720p까지만 있는 영상 → 720p로 저장
- [ ] mp3 저장 후 앨범 아트/제목 태그가 보이는지 (Windows 탐색기, macOS 음악 앱, Linux 파일 관리자/플레이어)
- [ ] 다운로드 중 취소 → `.part` 파일 정리
- [ ] 인터넷 끊김 → 실패 표시 후 다른 항목 계속 진행
- [ ] URL 목록: 같은 영상을 다른 형태로 3번 넣음 → 1개만 추가
- [ ] URL 목록: 잘못된 줄·빈 줄·`#` 메모가 섞임 → 정상 URL만 추가되고 잘못된 줄 번호 표시
- [ ] URL 목록: 일부가 비공개 영상 → 나머지는 모두 받고, 요약에 실패로 표시, 다시 시도 가능
- [ ] URL 목록 `.txt` 불러오기: UTF-8, UTF-8(BOM), Windows 메모장 CP949 파일 모두 읽힘
- [ ] 목록 처리 중 앱 종료 후 재실행 → 미완료 항목 복원
- [ ] 비공개/삭제 영상 → 알아보기 쉬운 오류 메시지
- [ ] Python·ffmpeg가 없는 깨끗한 PC에서 패키징된 앱 실행
- [ ] Linux: Ubuntu 22.04 / 24.04, Fedora에서 AppImage 실행 (GNOME-Wayland, KDE-X11 각각)
- [ ] Linux: 한국어 환경에서 기본 저장 위치가 `~/다운로드/ytd`로 잡힘
- [ ] Linux: 폴더 열기·파일 위치 열기가 Nautilus, Dolphin에서 동작
- [ ] Linux: 한글 입력기(ibus/fcitx)로 입력 칸에 한글 입력 가능
