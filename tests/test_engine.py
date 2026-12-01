import threading
from pathlib import Path

import pytest

from ytd.core import engine, paths
from ytd.core.options import AudioSpec, CommonSpec, VideoSpec

# 19초짜리 공개 영상 "Me at the zoo" — yt-dlp 자체 테스트에서도 쓰는 영상
TEST_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


def test_progress_tracker_combines_video_and_audio():
    seen = []
    t = engine._ProgressTracker(seen.append, None)
    t.set_formats({"requested_formats": [
        {"format_id": "137", "filesize": 800}, {"format_id": "140", "filesize": 200}]})
    info_v = {"format_id": "137"}
    t.download_hook({"status": "downloading", "downloaded_bytes": 400, "total_bytes": 800,
                     "info_dict": info_v, "tmpfilename": "/x/a.f137.mp4.part", "filename": "/x/a.f137.mp4"})
    assert seen[-1].percent == pytest.approx(40.0)
    t.download_hook({"status": "finished", "downloaded_bytes": 800, "total_bytes": 800, "info_dict": info_v})
    info_a = {**info_v, "format_id": "140"}
    t.download_hook({"status": "downloading", "downloaded_bytes": 100, "total_bytes": 200, "info_dict": info_a})
    assert seen[-1].percent == pytest.approx(90.0)


def test_progress_tracker_unknown_size_gives_none():
    seen = []
    t = engine._ProgressTracker(seen.append, None)
    t.download_hook({"status": "downloading", "downloaded_bytes": 10, "info_dict": {"format_id": "18"}})
    assert seen[-1].percent is None


def test_cancel_raises_and_cleanup_removes_temp_files(tmp_path):
    part = tmp_path / "a.mp4.part"
    frag = tmp_path / "a.mp4.part-Frag3"
    part.write_bytes(b"x")
    frag.write_bytes(b"x")
    cancel = threading.Event()
    t = engine._ProgressTracker(None, cancel)
    t.download_hook({"status": "downloading", "downloaded_bytes": 1, "info_dict": {"format_id": "18"},
                     "tmpfilename": str(part), "filename": str(tmp_path / "a.mp4")})
    cancel.set()
    with pytest.raises(engine.Cancelled):
        t.download_hook({"status": "downloading", "info_dict": {"format_id": "18"}})
    t.cleanup()
    assert not part.exists() and not frag.exists()


# ---------------- 실제 네트워크 테스트: pytest -m network ----------------

def _common(tmp_path: Path, archive: bool = False) -> CommonSpec:
    ffmpeg = paths.find_ffmpeg()
    if ffmpeg is None:
        pytest.skip("ffmpeg 없음")
    return CommonSpec(output_dir=tmp_path, ffmpeg_location=ffmpeg,
                      archive_dir=tmp_path / "archive" if archive else None)


@pytest.mark.network
def test_fetch_info(tmp_path):
    info = engine.fetch_info(TEST_URL, _common(tmp_path))
    assert info.id == "jNQXAC9IVRw" and info.title and not info.is_playlist


@pytest.mark.network
def test_download_video_mp4(tmp_path):
    import subprocess

    events = []
    r = engine.download(TEST_URL, VideoSpec(quality=360), _common(tmp_path), on_progress=events.append)
    assert r.ok and r.filepath and r.filepath.suffix == ".mp4" and r.filepath.stat().st_size > 0
    # 진행률은 영상+음성 합산이므로 중간에 되돌아가면 안 된다
    pcts = [e.percent for e in events if e.status == "downloading" and e.percent is not None]
    assert pcts == sorted(pcts)
    # mp4는 호환성을 위해 H.264
    ffprobe = _common(tmp_path).ffmpeg_location / "ffprobe"
    codec = subprocess.run([str(ffprobe), "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name", "-of", "csv=p=0", str(r.filepath)],
                           capture_output=True, text=True).stdout.strip()
    assert codec == "h264"


@pytest.mark.network
def test_download_audio_mp3_then_skip_by_archive(tmp_path):
    common = _common(tmp_path, archive=True)
    events = []
    r = engine.download(TEST_URL, AudioSpec(), common, on_progress=events.append)
    assert r.ok and r.filepath and r.filepath.suffix == ".mp3"
    assert any(e.stage == "음원 변환 중" for e in events)
    r2 = engine.download(TEST_URL, AudioSpec(), common)
    assert r2.ok and r2.skipped


@pytest.mark.network
def test_download_bad_url_gives_user_error(tmp_path):
    r = engine.download("https://www.youtube.com/watch?v=xxxxxxxxxxx", AudioSpec(), _common(tmp_path))
    assert not r.ok and r.error is not None


def test_download_reports_missing_ffmpeg(tmp_path):
    from ytd.core.options import AudioSpec
    common = CommonSpec(output_dir=tmp_path / "out", ffmpeg_location=tmp_path / "gone")
    r = engine.download("https://www.youtube.com/watch?v=jNQXAC9IVRw", AudioSpec(), common)
    assert not r.ok and "압축" in r.error.message and "ffmpeg" in r.error.detail


def test_failed_ffmpeg_check_is_forgotten():
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
    cache = FFmpegPostProcessor._version_cache
    cache["/x/ffmpeg"] = False
    cache["/y/ffmpeg"] = "7.0"
    engine._forget_failed_ffmpeg_checks()
    assert "/x/ffmpeg" not in cache and cache["/y/ffmpeg"] == "7.0" and None in cache
    cache.pop("/y/ffmpeg")
