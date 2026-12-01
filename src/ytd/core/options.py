"""사용자 선택 → yt-dlp 옵션 dict 변환. 네트워크 없이 테스트할 수 있도록 순수 함수로 유지한다."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Literal, Union

VIDEO_QUALITIES: tuple[int, ...] = (2160, 1440, 1080, 720, 480, 360)
VIDEO_CONTAINERS = ("mp4", "mkv")
AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")
AUDIO_BITRATES = (128, 192, 320)
LOSSY_AUDIO = {"mp3", "m4a", "opus"}
# 앨범 아트를 넣을 수 없는 포맷
NO_THUMBNAIL_AUDIO = {"wav"}


class FilenameStyle(str, Enum):
    TITLE = "title"              # 제목.mp4
    TITLE_ID = "title_id"        # 제목 [ID].mp4
    INDEX_TITLE = "index_title"  # 001 - 제목.mp4 (재생목록 번호가 있을 때만 번호 붙음)


# Windows 경로 길이 제한(260자)을 피하려고 제목을 150바이트로 자른다.
_TITLE = "%(title).150B"
FILENAME_TEMPLATES: dict[FilenameStyle, str] = {
    FilenameStyle.TITLE: f"{_TITLE}.%(ext)s",
    FilenameStyle.TITLE_ID: f"{_TITLE} [%(id)s].%(ext)s",
    FilenameStyle.INDEX_TITLE: f"%(playlist_index&{{:03d}} - |)s{_TITLE}.%(ext)s",
}


@dataclass(frozen=True)
class VideoSpec:
    quality: Union[Literal["best"], int] = "best"
    container: str = "mp4"
    subtitles: tuple[str, ...] = ()   # 예: ("ko", "en"). 비어 있으면 자막 안 받음
    auto_subtitles: bool = False      # 자동 생성 자막 포함
    embed_thumbnail: bool = False

    def __post_init__(self) -> None:
        if self.quality != "best" and self.quality not in VIDEO_QUALITIES:
            raise ValueError(f"지원하지 않는 화질: {self.quality}")
        if self.container not in VIDEO_CONTAINERS:
            raise ValueError(f"지원하지 않는 컨테이너: {self.container}")

    @property
    def label(self) -> str:
        return "최고" if self.quality == "best" else f"{self.quality}p"


@dataclass(frozen=True)
class AudioSpec:
    format: str = "mp3"
    bitrate: int = 192
    embed_thumbnail: bool = True

    def __post_init__(self) -> None:
        if self.format not in AUDIO_FORMATS:
            raise ValueError(f"지원하지 않는 음원 포맷: {self.format}")
        if self.bitrate not in AUDIO_BITRATES:
            raise ValueError(f"지원하지 않는 음질: {self.bitrate}")

    @property
    def label(self) -> str:
        return f"{self.format} {self.bitrate}k" if self.format in LOSSY_AUDIO else self.format


Spec = Union[VideoSpec, AudioSpec]


def spec_slug(spec: Spec) -> str:
    """결과 파일 종류를 나타내는 이름. 중복 판단(이미 받음)은 영상 ID + 이 값으로 한다.
    자막/썸네일 여부처럼 같은 파일의 부가 옵션은 포함하지 않는다."""
    if isinstance(spec, VideoSpec):
        return f"video-{spec.container}-{spec.quality}"
    if spec.format in LOSSY_AUDIO:
        return f"audio-{spec.format}-{spec.bitrate}"
    return f"audio-{spec.format}"


@dataclass(frozen=True)
class CommonSpec:
    output_dir: Path
    filename_style: FilenameStyle = FilenameStyle.TITLE
    archive_dir: Path | None = None         # 받은 기록 폴더. 형식별 파일로 나눠 저장. None이면 중복 검사 안 함
    ffmpeg_location: Path | None = None
    cookies_from_browser: str | None = None  # "chrome", "firefox", "edge", "safari" ...
    cookie_file: Path | None = None
    no_playlist: bool = True                # watch?v=..&list=.. 를 영상 1개로 처리
    js_runtimes: dict | None = None         # yt-dlp js_runtimes. None이면 yt-dlp 기본값(deno)
    extra: dict = field(default_factory=dict)


def video_format_selector(spec: VideoSpec) -> str:
    """고른 화질 이하에서 최고 화질을 고른다. 조건에 맞는 게 전혀 없으면 마지막으로 아무 최고 화질."""
    h = "" if spec.quality == "best" else f"[height<={spec.quality}]"
    if spec.container == "mp4":
        choices = [
            f"bv*{h}[ext=mp4]+ba[ext=m4a]",  # 재인코딩 없이 mp4로 합칠 수 있는 조합
            f"b{h}[ext=mp4]",
            f"bv*{h}+ba",
            f"b{h}",
        ]
    else:
        choices = [f"bv*{h}+ba", f"b{h}"]
    choices.append("bv*+ba/b")
    return "/".join(choices)


# Windows 경로 한도(260자)에서 다운로드 중 붙는 꼬리(.f399.mp4.part, .temp.m4a, .en.vtt 등)를 위해 남겨 둘 여유
_WIN_MAX_PATH = 259
_WIN_SUFFIX_RESERVE = 30
_MIN_NAME = 20


def windows_name_limit(output_dir: Path, platform: str | None = None) -> int | None:
    """Windows에서 파일 이름(확장자 제외)에 쓸 수 있는 최대 글자 수. 다른 OS는 None."""
    if not (platform or sys.platform).startswith("win"):
        return None
    room = _WIN_MAX_PATH - len(str(output_dir)) - 1 - _WIN_SUFFIX_RESERVE
    return max(_MIN_NAME, room)


def build_options(spec: Spec, common: CommonSpec) -> dict:
    """yt-dlp YoutubeDL에 넘길 옵션 dict를 만든다 (hook·logger는 engine에서 추가)."""
    opts: dict = {
        "paths": {"home": str(common.output_dir)},
        "outtmpl": {"default": FILENAME_TEMPLATES[common.filename_style]},
        # 모든 OS에서 Windows 파일명 규칙을 적용해 결과 파일명을 통일한다.
        "windowsfilenames": True,
        "noplaylist": common.no_playlist,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 20,
        "quiet": True,
        "noprogress": True,
        "no_color": True,
        "overwrites": False,
    }
    trim = windows_name_limit(common.output_dir)
    if trim is not None:
        opts["trim_file_name"] = trim
    if common.js_runtimes is not None:
        opts["js_runtimes"] = common.js_runtimes
    if common.archive_dir is not None:
        opts["download_archive"] = str(common.archive_dir / f"{spec_slug(spec)}.txt")
    if common.ffmpeg_location is not None:
        opts["ffmpeg_location"] = str(common.ffmpeg_location)
    if common.cookie_file is not None:
        opts["cookiefile"] = str(common.cookie_file)
    elif common.cookies_from_browser:
        opts["cookiesfrombrowser"] = (common.cookies_from_browser, None, None, None)

    postprocessors: list[dict] = []
    embed_thumb = False

    if isinstance(spec, VideoSpec):
        opts["format"] = video_format_selector(spec)
        opts["merge_output_format"] = spec.container
        if spec.container == "mp4":
            # mp4는 호환성 우선: 같은 해상도면 H.264/AAC를 고른다 (AV1은 구형 PC 기본 플레이어에서 재생 안 됨).
            # res를 맨 앞에 둬서 H.264가 없는 1440p/4K는 그대로 높은 해상도를 받는다.
            opts["format_sort"] = ["res", "vcodec:h264", "acodec:aac"]
        if spec.subtitles:
            opts["writesubtitles"] = True
            opts["writeautomaticsub"] = spec.auto_subtitles
            opts["subtitleslangs"] = list(spec.subtitles)
            postprocessors.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})
        embed_thumb = spec.embed_thumbnail
    elif isinstance(spec, AudioSpec):
        opts["format"] = "ba/b"
        extract = {"key": "FFmpegExtractAudio", "preferredcodec": spec.format, "nopostoverwrites": False}
        if spec.format in LOSSY_AUDIO:
            extract["preferredquality"] = str(spec.bitrate)
        postprocessors.append(extract)
        embed_thumb = spec.embed_thumbnail and spec.format not in NO_THUMBNAIL_AUDIO
    else:  # pragma: no cover
        raise TypeError(f"알 수 없는 spec: {spec!r}")

    postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": True})
    if embed_thumb:
        opts["writethumbnail"] = True
        # 유튜브 썸네일은 webp인 경우가 많아 jpg로 바꾼 뒤 삽입한다.
        postprocessors.insert(0, {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})
        postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})

    opts["postprocessors"] = postprocessors
    opts.update(common.extra)
    return opts
