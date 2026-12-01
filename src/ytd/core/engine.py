"""yt-dlp 실행: 정보 조회, 다운로드, 진행률, 취소."""
from __future__ import annotations

import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
from yt_dlp.utils import DownloadCancelled

from .errors import UserError, to_user_error
from .options import CommonSpec, Spec, build_options

# 후처리기 이름 → 화면에 보여줄 단계
_PP_LABELS = {
    "Merger": "영상·음성 합치는 중",
    "FFmpegMerger": "영상·음성 합치는 중",
    "ExtractAudio": "음원 변환 중",
    "FFmpegExtractAudio": "음원 변환 중",
    "EmbedThumbnail": "썸네일 넣는 중",
    "FFmpegMetadata": "태그 기록 중",
    "Metadata": "태그 기록 중",
    "FFmpegEmbedSubtitle": "자막 넣는 중",
    "EmbedSubtitle": "자막 넣는 중",
    "FFmpegThumbnailsConvertor": "썸네일 변환 중",
    "ThumbnailsConvertor": "썸네일 변환 중",
}


class Cancelled(DownloadCancelled):
    msg = "사용자가 취소했습니다."


@dataclass
class Progress:
    status: str                    # "downloading" | "processing" | "finished"
    percent: float | None = None   # 0~100, 전체(영상+음성 합산) 기준
    downloaded: int = 0
    total: int | None = None
    speed: float | None = None     # bytes/s
    eta: int | None = None         # 초
    stage: str = ""                # "다운로드 중", "음원 변환 중" ...


@dataclass
class VideoInfo:
    id: str
    title: str
    url: str
    uploader: str | None = None
    duration: float | None = None
    thumbnail: str | None = None
    is_playlist: bool = False
    entries: list["VideoInfo"] = field(default_factory=list)

    @property
    def entry_count(self) -> int:
        return len(self.entries)


@dataclass
class Result:
    url: str
    ok: bool
    skipped: bool = False          # 이미 받은 영상 (archive)
    cancelled: bool = False
    filepath: Path | None = None
    title: str | None = None
    error: UserError | None = None


class _Logger:
    """yt-dlp 출력을 화면 대신 모아둔다."""

    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self.skipped_by_archive = False

    def debug(self, msg: str) -> None:
        if "has already been recorded in the archive" in msg:
            self.skipped_by_archive = True

    info = debug

    def warning(self, msg: str) -> None:
        self.warnings.append(msg)

    def error(self, msg: str) -> None:
        self.errors.append(msg)


class _ProgressTracker:
    """영상+음성처럼 여러 파일을 받을 때 전체 진행률을 계산한다."""

    def __init__(self, on_progress: Callable[[Progress], None] | None, cancel: threading.Event | None):
        self.on_progress = on_progress
        self.cancel = cancel
        self.sizes: dict[str, int | None] = {}
        self.done: dict[str, int] = {}
        self.temp_files: set[Path] = set()

    def _check_cancel(self) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled()

    def download_hook(self, d: dict) -> None:
        self._check_cancel()
        info = d.get("info_dict") or {}
        if d.get("tmpfilename"):
            self.temp_files.add(Path(d["tmpfilename"]))
        if d.get("filename"):
            self.temp_files.add(Path(d["filename"] + ".ytdl"))

        fid = str(info.get("format_id"))
        self.sizes.setdefault(fid, info.get("filesize") or info.get("filesize_approx"))
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if total:
            self.sizes[fid] = int(total)
        self.done[fid] = int(d.get("downloaded_bytes") or 0)
        if d.get("status") == "finished" and self.sizes.get(fid):
            self.done[fid] = self.sizes[fid]  # type: ignore[assignment]

        known = [s for s in self.sizes.values() if s]
        all_total = sum(known) if len(known) == len(self.sizes) else None
        downloaded = sum(self.done.values())
        percent = min(100.0, downloaded * 100 / all_total) if all_total else None

        self._emit(Progress(
            status="downloading", percent=percent, downloaded=downloaded, total=all_total,
            speed=d.get("speed"), eta=d.get("eta"), stage="다운로드 중",
        ))

    def set_formats(self, info: dict) -> None:
        """다운로드 직전에 받을 포맷 목록을 기록한다 (진행 hook에는 전체 목록이 오지 않음)."""
        self.sizes.clear()
        self.done.clear()
        for f in info.get("requested_formats") or [info]:
            self.sizes[str(f.get("format_id"))] = f.get("filesize") or f.get("filesize_approx")

    def postprocessor_hook(self, d: dict) -> None:
        self._check_cancel()
        if d.get("status") == "started":
            name = d.get("postprocessor", "")
            self._emit(Progress(status="processing", percent=100.0, stage=_PP_LABELS.get(name, "마무리 중")))

    def _emit(self, p: Progress) -> None:
        if self.on_progress is not None:
            self.on_progress(p)

    def cleanup(self) -> None:
        """취소/실패 시 남은 임시 파일(.part, .ytdl, 조각 파일)을 지운다."""
        for f in list(self.temp_files):
            for target in [f, *f.parent.glob(f.name + "-Frag*")] if f.parent.exists() else [f]:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass


class _FormatProbe(PostProcessor):
    """포맷 선택이 끝난 뒤, 다운로드 직전에 실행되어 tracker에 포맷 목록을 알려준다."""

    def __init__(self, tracker: _ProgressTracker):
        super().__init__()
        self.tracker = tracker

    def run(self, info):
        self.tracker.set_formats(info)
        return [], info


def _final_path(info: dict) -> Path | None:
    for d in info.get("requested_downloads") or []:
        if d.get("filepath"):
            return Path(d["filepath"])
    return Path(info["filepath"]) if info.get("filepath") else None


def _to_video_info(info: dict) -> VideoInfo:
    is_playlist = info.get("_type") == "playlist"
    entries = []
    if is_playlist:
        for e in info.get("entries") or []:
            if not e:
                continue
            entries.append(VideoInfo(
                id=e.get("id", ""),
                title=e.get("title") or e.get("id", ""),
                url=e.get("url") or e.get("webpage_url") or f"https://www.youtube.com/watch?v={e.get('id')}",
                uploader=e.get("uploader") or e.get("channel"),
                duration=e.get("duration"),
                thumbnail=(e.get("thumbnails") or [{}])[-1].get("url") if e.get("thumbnails") else e.get("thumbnail"),
            ))
    return VideoInfo(
        id=info.get("id", ""),
        title=info.get("title") or info.get("id", ""),
        url=info.get("webpage_url") or info.get("original_url") or "",
        uploader=info.get("uploader") or info.get("channel"),
        duration=info.get("duration"),
        thumbnail=info.get("thumbnail"),
        is_playlist=is_playlist,
        entries=entries,
    )


class InfoError(Exception):
    def __init__(self, error: UserError):
        super().__init__(error.message)
        self.error = error


def fetch_info(url: str, common: CommonSpec) -> VideoInfo:
    """다운로드 없이 정보만 가져온다. 재생목록은 항목 목록만 빠르게(flat) 가져온다."""
    logger = _Logger()
    opts = {
        "quiet": True,
        "no_color": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "noplaylist": common.no_playlist,
        "logger": logger,
        "socket_timeout": 20,
    }
    if common.js_runtimes is not None:
        opts["js_runtimes"] = common.js_runtimes
    if common.cookie_file is not None:
        opts["cookiefile"] = str(common.cookie_file)
    elif common.cookies_from_browser:
        opts["cookiesfrombrowser"] = (common.cookies_from_browser, None, None, None)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:  # yt-dlp는 다양한 예외를 던진다
        raise InfoError(to_user_error(e)) from e
    if not info:
        raise InfoError(to_user_error(logger.errors[-1] if logger.errors else "정보를 가져오지 못했습니다."))
    return _to_video_info(info)


def _missing_ffmpeg(location: Path | None) -> Path | None:
    """지정된 ffmpeg 폴더에 ffmpeg/ffprobe가 지금도 있는지. 없으면 없는 파일 경로."""
    if location is None:
        return None
    exts = [".exe", ""] if sys.platform.startswith("win") else [""]
    for name in ("ffmpeg", "ffprobe"):
        if not any((location / (name + e)).is_file() for e in exts):
            return location / (name + exts[0])
    return None


def _forget_failed_ffmpeg_checks() -> None:
    """yt-dlp는 ffmpeg 버전 확인 결과를 프로그램이 끝날 때까지 기억한다.

    한 번 일시적으로 실행에 실패하면(백신 검사 중 등) 이후 모든 다운로드가 'ffmpeg not found'가
    되므로, 실패한 기록만 지워 다음 다운로드에서 다시 확인하게 한다.
    """
    cache = getattr(FFmpegPostProcessor, "_version_cache", None)
    if isinstance(cache, dict):
        for key in [k for k, v in cache.items() if k is not None and not v]:
            cache.pop(key, None)


def download(
    url: str,
    spec: Spec,
    common: CommonSpec,
    on_progress: Callable[[Progress], None] | None = None,
    cancel: threading.Event | None = None,
) -> Result:
    """영상 1개를 받는다. 예외를 던지지 않고 항상 Result를 돌려준다."""
    try:
        common.output_dir.mkdir(parents=True, exist_ok=True)
        if common.archive_dir is not None:
            common.archive_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return Result(url, ok=False, error=to_user_error(e))

    missing = _missing_ffmpeg(common.ffmpeg_location)
    if missing is not None:
        return Result(url, ok=False, error=UserError(
            "ffmpeg 파일이 사라졌습니다. 압축 파일 안에서 바로 실행했거나 백신이 지웠을 수 있습니다. "
            "압축을 모두 푼 폴더에서 프로그램을 다시 실행하세요.", f"없는 파일: {missing}"))
    _forget_failed_ffmpeg_checks()

    logger = _Logger()
    tracker = _ProgressTracker(on_progress, cancel)
    opts = build_options(spec, common)
    opts["logger"] = logger
    opts["progress_hooks"] = [tracker.download_hook]
    opts["postprocessor_hooks"] = [tracker.postprocessor_hook]

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.add_post_processor(_FormatProbe(tracker), when="before_dl")
            info = ydl.extract_info(url, download=True)
    except Cancelled:
        tracker.cleanup()
        return Result(url, ok=False, cancelled=True)
    except Exception as e:
        tracker.cleanup()
        return Result(url, ok=False, error=to_user_error(e))

    if info is None:
        if logger.skipped_by_archive:
            return Result(url, ok=True, skipped=True)
        return Result(url, ok=False, error=to_user_error(logger.errors[-1] if logger.errors else "알 수 없는 오류"))

    if info.get("_type") == "playlist":
        # 재생목록 전체 받기는 M4에서 항목별로 처리한다. 여기서는 요약만.
        return Result(url, ok=True, title=info.get("title"))

    path = _final_path(info)
    if path is None and logger.skipped_by_archive:
        return Result(url, ok=True, skipped=True, title=info.get("title"))
    tracker._emit(Progress(status="finished", percent=100.0, stage="완료"))
    return Result(url, ok=True, filepath=path, title=info.get("title"))
