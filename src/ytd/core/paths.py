"""OS별 경로: 기본 저장 위치, 설정 폴더, 동봉된 ffmpeg 찾기."""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import platformdirs

from ytd import APP_NAME

# 소스 트리 기준 위치: src/ytd/core/paths.py → 프로젝트 루트
_PROJECT_ROOT = Path(__file__).resolve().parents[3]


def platform_key(platform: str | None = None) -> str:
    p = platform or sys.platform
    if p.startswith("win"):
        return "win"
    if p == "darwin":
        return "mac"
    return "linux"


def default_output_dir() -> Path:
    # platformdirs는 Linux에서 XDG 사용자 폴더(~/다운로드 등)를 따른다.
    return Path(platformdirs.user_downloads_dir()) / APP_NAME


def config_dir() -> Path:
    # Windows %APPDATA%\ytd, macOS ~/Library/Application Support/ytd, Linux ~/.config/ytd
    return Path(platformdirs.user_config_dir(APP_NAME, appauthor=False, roaming=True))


def archive_dir() -> Path:
    """받은 영상 기록. 형식별로 파일이 나뉜다 (예: archive/audio-mp3-192.txt)."""
    return config_dir() / "archive"


def _ffmpeg_exe_name(platform: str | None = None) -> str:
    return "ffmpeg.exe" if platform_key(platform) == "win" else "ffmpeg"


def bundled_ffmpeg_dirs(platform: str | None = None) -> list[Path]:
    """동봉된 ffmpeg를 찾을 후보 폴더 (우선순위 순)."""
    return bundled_dirs("ffmpeg", platform)


def find_ffmpeg(platform: str | None = None) -> Path | None:
    """ffmpeg가 들어 있는 폴더를 돌려준다. 동봉본 → 시스템 PATH 순. 없으면 None."""
    exe = _ffmpeg_exe_name(platform)
    for d in bundled_ffmpeg_dirs(platform):
        if (d / exe).is_file():
            return d
    found = shutil.which("ffmpeg")
    return Path(found).parent if found else None


_ZIP_TEMP = re.compile(r"(?i)\.zip$")


def running_from_zip(executable: str | None = None) -> bool:
    """Windows 탐색기에서 압축을 풀지 않고 zip 안의 exe를 실행했는지.

    탐색기는 임시 폴더(예: %TEMP%\\Temp1_ytd-windows-x64.zip\\)에 잠깐 풀었다가 지운다.
    그러면 처음엔 되다가 도중에 ffmpeg 같은 파일이 사라진다.
    """
    folders = re.split(r"[\\/]", executable or sys.executable)[:-1]
    return any(_ZIP_TEMP.search(part) for part in folders)


def _exe(name: str, platform: str | None = None) -> str:
    return f"{name}.exe" if platform_key(platform) == "win" else name


def bundled_dirs(kind: str, platform: str | None = None) -> list[Path]:
    """앱에 동봉된 도구 폴더 후보 (PyInstaller 번들 → 소스 트리 vendor/)."""
    dirs: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / kind)
    dirs.append(_PROJECT_ROOT / "vendor" / kind / platform_key(platform))
    return dirs


def js_runtimes(platform: str | None = None) -> dict:
    """yt-dlp `js_runtimes` 옵션. 유튜브의 서명 계산에 JavaScript 런타임이 필요하다.

    동봉된 deno가 있으면 그것만 쓴다. 없으면 시스템에 설치된 deno·node·bun 중 있는 것을 쓴다.
    """
    exe = _exe("deno", platform)
    for d in bundled_dirs("deno", platform):
        if (d / exe).is_file():
            return {"deno": {"path": str(d / exe)}}
    return {"deno": {}, "node": {}, "bun": {}}


def asset(name: str) -> Path | None:
    """앱 아이콘 등 리소스 파일."""
    meipass = getattr(sys, "_MEIPASS", None)
    for d in ([Path(meipass) / "assets"] if meipass else []) + [_PROJECT_ROOT / "assets"]:
        if (d / name).is_file():
            return d / name
    return None


def licenses_dir() -> Path | None:
    """오픈소스 고지 폴더 (패키징된 앱: 앱 안 licenses/, 개발: build/licenses 또는 licenses/)."""
    meipass = getattr(sys, "_MEIPASS", None)
    cands = ([Path(meipass) / "licenses"] if meipass else []) + \
        [_PROJECT_ROOT / "build" / "licenses", _PROJECT_ROOT / "licenses"]
    return next((d for d in cands if d.is_dir()), None)


def settings_file() -> Path:
    return config_dir() / "settings.json"


def queue_file() -> Path:
    """끝나지 않은 대기열 (다음 실행 때 복원)."""
    return config_dir() / "queue.json"


_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_folder_name(name: str, max_len: int = 80) -> str:
    """재생목록 제목 → 모든 OS(특히 Windows)에서 쓸 수 있는 폴더 이름."""
    cleaned = _FORBIDDEN.sub("_", re.sub(r"\s+", " ", name)).strip().rstrip(". ")
    cleaned = cleaned[:max_len].rstrip(". ")
    if not cleaned:
        return "재생목록"
    if cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = "_" + cleaned
    return cleaned
