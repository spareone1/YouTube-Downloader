"""사용자 설정: JSON 파일로 저장/로드. 잘못된 값은 기본값으로 바로잡는다."""
from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass, fields
from http.cookiejar import LoadError, MozillaCookieJar
from pathlib import Path

from .options import AUDIO_BITRATES, AUDIO_FORMATS, VIDEO_CONTAINERS, VIDEO_QUALITIES, FilenameStyle
from .paths import platform_key

COOKIE_MODES = ("none", "browser", "file")

# yt-dlp가 지원하는 브라우저 중 OS별로 의미 있는 것 (앞쪽이 흔한 것)
_BROWSERS = {
    "mac": ("chrome", "safari", "firefox", "edge", "whale", "brave", "opera", "vivaldi", "chromium"),
    "win": ("chrome", "edge", "firefox", "whale", "brave", "opera", "vivaldi", "chromium"),
    "linux": ("chrome", "firefox", "chromium", "brave", "edge", "opera", "vivaldi"),
}
BROWSER_LABELS = {
    "chrome": "Chrome", "safari": "Safari", "firefox": "Firefox", "edge": "Edge", "whale": "Whale",
    "brave": "Brave", "opera": "Opera", "vivaldi": "Vivaldi", "chromium": "Chromium",
}


def browsers_for_platform(platform: str | None = None) -> tuple[str, ...]:
    return _BROWSERS[platform_key(platform)]


@dataclass(frozen=True)
class Settings:
    # 메인 화면에서 마지막으로 쓴 값 (다음 실행 때 그대로)
    output_dir: str = ""                 # 빈 값이면 OS 기본 다운로드 폴더/ytd
    mode: str = "video"                  # "video" | "audio"
    video_quality: str | int = "best"
    video_container: str = "mp4"
    video_subtitles: bool = False
    video_thumbnail: bool = False
    audio_format: str = "mp3"
    audio_bitrate: int = 192
    audio_thumbnail: bool = True
    playlist_folder: bool = True         # 재생목록 선택 창의 "폴더 만들고 번호 붙이기"
    window_geometry: str = ""            # Qt saveGeometry (base64)

    # 설정 창
    max_concurrent: int = 2              # 1~3
    skip_downloaded: bool = True
    filename_style: str = FilenameStyle.TITLE.value
    subtitle_langs: str = "ko,en"
    auto_subtitles: bool = False
    cookies_mode: str = "none"           # "none" | "browser" | "file"
    cookies_browser: str = "chrome"
    cookies_file: str = ""
    prefer_video_over_list: bool = True  # watch?v=..&list=.. → 영상 1개

    @property
    def subtitle_lang_list(self) -> tuple[str, ...]:
        return tuple(x.strip() for x in self.subtitle_langs.replace(" ", ",").split(",") if x.strip())

    def validated(self) -> "Settings":
        """범위를 벗어난 값을 기본값으로 바꾼 사본."""
        d = Settings()
        fixes: dict = {}

        def check(name, ok):
            if not ok:
                fixes[name] = getattr(d, name)

        check("mode", self.mode in ("video", "audio"))
        check("video_quality", self.video_quality == "best" or self.video_quality in VIDEO_QUALITIES)
        check("video_container", self.video_container in VIDEO_CONTAINERS)
        check("audio_format", self.audio_format in AUDIO_FORMATS)
        check("audio_bitrate", self.audio_bitrate in AUDIO_BITRATES)
        check("max_concurrent", isinstance(self.max_concurrent, int) and 1 <= self.max_concurrent <= 3)
        check("filename_style", self.filename_style in (FilenameStyle.TITLE.value, FilenameStyle.TITLE_ID.value))
        check("cookies_mode", self.cookies_mode in COOKIE_MODES)
        check("cookies_browser", self.cookies_browser in BROWSER_LABELS)
        for f in fields(self):  # 타입이 bool/str이어야 하는 값
            v = getattr(self, f.name)
            default = getattr(d, f.name)
            if isinstance(default, bool) and not isinstance(v, bool):
                fixes[f.name] = default
            elif isinstance(default, str) and f.name != "video_quality" and not isinstance(v, str):
                fixes[f.name] = default
        return dataclasses.replace(self, **fixes) if fixes else self


def load(path: Path | None) -> Settings:
    if path is None:
        return Settings()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in data.items() if k in known}).validated()


def save(path: Path | None, settings: Settings) -> None:
    if path is None:
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dataclasses.asdict(settings), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- 쿠키 확인

def check_cookie_file(path: Path) -> tuple[bool, str]:
    p = Path(path)
    if not p.is_file():
        return False, "파일을 찾을 수 없습니다."
    jar = MozillaCookieJar()
    try:
        jar.load(str(p), ignore_discard=True, ignore_expires=True)
    except (LoadError, OSError, UnicodeDecodeError) as e:
        return False, f"cookies.txt 형식이 아닙니다 (Netscape 형식이어야 합니다): {e}"
    yt = sum(1 for c in jar if c.domain.lstrip(".").endswith("youtube.com"))
    if not yt:
        return False, "파일에 YouTube 쿠키가 없습니다. YouTube에 로그인한 상태에서 다시 내보내세요."
    return True, f"YouTube 쿠키 {yt}개를 찾았습니다."


def check_browser_cookies(browser: str) -> tuple[bool, str]:
    """브라우저에서 YouTube 쿠키를 읽어본다. 시간이 걸릴 수 있으니 작업 스레드에서 부를 것."""
    from yt_dlp.cookies import extract_cookies_from_browser

    from .errors import to_user_error

    class _Quiet:
        def debug(self, *_a, **_k): ...
        def info(self, *_a, **_k): ...
        def warning(self, *_a, **_k): ...
        def error(self, *_a, **_k): ...

    try:
        jar = extract_cookies_from_browser(browser, logger=_Quiet())
    except Exception as e:
        return False, to_user_error(e).message
    yt = [c for c in jar if c.domain.lstrip(".").endswith("youtube.com")]
    if not yt:
        return False, f"{BROWSER_LABELS.get(browser, browser)}에서 YouTube 쿠키를 찾지 못했습니다. 그 브라우저로 YouTube에 로그인하세요."
    logged_in = any(c.name in ("SID", "__Secure-3PSID", "LOGIN_INFO") for c in yt)
    note = "로그인 상태입니다." if logged_in else "로그인 쿠키는 없습니다 (로그인 안 된 상태)."
    return True, f"YouTube 쿠키 {len(yt)}개를 찾았습니다. {note}"
