"""URL 목록 입력 파싱: 추출 · 정규화 · 중복 제거 · 잘못된 줄 보고. 순수 함수."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_LIST_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com",
}
_SPLIT = re.compile(r"[\s,]+")
_STRIP = "\"'<>()[]「」“”‘’"
# 경로 뒤에 영상 ID가 오는 형태
_PATH_VIDEO = re.compile(r"^/(?:shorts|live|embed|v|e)/([A-Za-z0-9_-]{11})")
# 채널: /@handle, /channel/UC..., /c/name, /user/name (+ /videos 등)
_PATH_CHANNEL = re.compile(r"^/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)")


@dataclass(frozen=True)
class ParsedUrl:
    url: str        # 정규화된 URL
    kind: str       # "video" | "playlist" | "channel"
    key: str        # 중복 비교용: "v:<id>", "p:<id>", "c:<path>"
    line_no: int    # 1부터


@dataclass
class ParseResult:
    items: list[ParsedUrl] = field(default_factory=list)
    duplicates: int = 0
    invalid: list[tuple[int, str]] = field(default_factory=list)  # (줄 번호, 원래 줄)

    @property
    def summary(self) -> str:
        return f"{len(self.items)}개 인식됨 · 중복 {self.duplicates} · 잘못된 줄 {len(self.invalid)}"


def normalize(token: str, prefer_video: bool = True) -> tuple[str, str, str] | None:
    """URL 하나를 (정규화 URL, 종류, 키)로 바꾼다. 유튜브 URL이 아니면 None."""
    token = token.strip().strip(_STRIP)
    if not token:
        return None
    if "://" not in token:
        token = "https://" + token
    try:
        parts = urlsplit(token)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or host not in _HOSTS:
        return None
    path = parts.path or "/"
    q = parse_qs(parts.query)
    vid = (q.get("v") or [None])[0]
    lst = (q.get("list") or [None])[0]

    if host.endswith("youtu.be"):
        vid = path.strip("/").split("/")[0] or None
    elif m := _PATH_VIDEO.match(path):
        vid = m.group(1)
    elif path.rstrip("/") not in ("/watch", "/playlist"):
        if m := _PATH_CHANNEL.match(path):
            ch = m.group(1)
            return f"https://www.youtube.com/{ch}/videos", "channel", f"c:{ch.lower()}"
        return None

    has_video = bool(vid and _VIDEO_ID.match(vid))
    has_list = bool(lst and _LIST_ID.match(lst))
    if has_video and (prefer_video or not has_list):
        return f"https://www.youtube.com/watch?v={vid}", "video", f"v:{vid}"
    if has_list:
        return f"https://www.youtube.com/playlist?list={lst}", "playlist", f"p:{lst}"
    return None


def parse_text(text: str, existing_keys: set[str] | frozenset[str] = frozenset(),
               prefer_video: bool = True) -> ParseResult:
    """여러 줄 텍스트에서 URL을 뽑는다. existing_keys에 있는 것(이미 대기열에 있음)도 중복으로 센다."""
    result = ParseResult()
    seen = set(existing_keys)
    for line_no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        bad = False
        for token in _SPLIT.split(stripped):
            if not token:
                continue
            parsed = normalize(token, prefer_video)
            if parsed is None:
                bad = True
                continue
            url, kind, key = parsed
            if key in seen:
                result.duplicates += 1
                continue
            seen.add(key)
            result.items.append(ParsedUrl(url, kind, key, line_no))
        if bad:
            result.invalid.append((line_no, stripped))
    return result


def read_text_file(path: Path) -> str:
    """URL 목록 파일 읽기. UTF-8(BOM 포함) → CP949(Windows 메모장 한국어) 순으로 시도한다."""
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
