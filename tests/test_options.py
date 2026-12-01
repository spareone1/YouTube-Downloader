from pathlib import Path

import pytest

from ytd.core.options import (
    AudioSpec, CommonSpec, FilenameStyle, VideoSpec, build_options, video_format_selector,
)

COMMON = CommonSpec(output_dir=Path("/out"))


def pp_keys(opts):
    return [p["key"] for p in opts["postprocessors"]]


def test_video_best_mp4_prefers_mp4_m4a_and_falls_back():
    fmt = video_format_selector(VideoSpec())
    assert fmt.split("/")[0] == "bv*[ext=mp4]+ba[ext=m4a]"
    assert fmt.endswith("bv*+ba/b")


def test_video_height_limit_applies_to_every_choice_except_last_resort():
    fmt = video_format_selector(VideoSpec(quality=720))
    parts = fmt.split("/")
    assert all("[height<=720]" in p for p in parts[:-2])
    assert parts[0] == "bv*[height<=720][ext=mp4]+ba[ext=m4a]"


def test_video_mkv_has_no_ext_filter():
    fmt = video_format_selector(VideoSpec(quality=1080, container="mkv"))
    assert "ext=" not in fmt
    opts = build_options(VideoSpec(container="mkv"), COMMON)
    assert opts["merge_output_format"] == "mkv"
    assert "format_sort" not in opts  # mkv는 최신 코덱(AV1/VP9) 허용


def test_video_mp4_prefers_h264_at_same_resolution():
    assert build_options(VideoSpec(), COMMON)["format_sort"] == ["res", "vcodec:h264", "acodec:aac"]


@pytest.mark.parametrize("bad", [{"quality": 999}, {"container": "avi"}])
def test_video_spec_rejects_unknown_values(bad):
    with pytest.raises(ValueError):
        VideoSpec(**bad)


def test_video_subtitles_and_thumbnail():
    opts = build_options(VideoSpec(subtitles=("ko", "en"), auto_subtitles=True, embed_thumbnail=True), COMMON)
    assert opts["writesubtitles"] and opts["writeautomaticsub"]
    assert opts["subtitleslangs"] == ["ko", "en"]
    keys = pp_keys(opts)
    assert keys[0] == "FFmpegThumbnailsConvertor"
    assert "FFmpegEmbedSubtitle" in keys and keys[-1] == "EmbedThumbnail"
    assert opts["writethumbnail"] is True


def test_video_without_extras_has_only_metadata():
    opts = build_options(VideoSpec(), COMMON)
    assert pp_keys(opts) == ["FFmpegMetadata"]
    assert "writethumbnail" not in opts and "writesubtitles" not in opts


def test_audio_mp3_default():
    opts = build_options(AudioSpec(), COMMON)
    assert opts["format"] == "ba/b"
    assert pp_keys(opts) == ["FFmpegThumbnailsConvertor", "FFmpegExtractAudio", "FFmpegMetadata", "EmbedThumbnail"]
    extract = opts["postprocessors"][1]
    assert extract["preferredcodec"] == "mp3" and extract["preferredquality"] == "192"


def test_audio_lossless_has_no_bitrate():
    extract = build_options(AudioSpec(format="flac"), COMMON)["postprocessors"][1]
    assert extract["preferredcodec"] == "flac" and "preferredquality" not in extract


def test_audio_wav_skips_thumbnail():
    opts = build_options(AudioSpec(format="wav"), COMMON)
    assert "EmbedThumbnail" not in pp_keys(opts)
    assert "writethumbnail" not in opts


@pytest.mark.parametrize("bad", [{"format": "aac"}, {"bitrate": 256}])
def test_audio_spec_rejects_unknown_values(bad):
    with pytest.raises(ValueError):
        AudioSpec(**bad)


def test_common_options():
    common = CommonSpec(
        output_dir=Path("/out"),
        filename_style=FilenameStyle.TITLE_ID,
        archive_dir=Path("/cfg/archive"),
        ffmpeg_location=Path("/ff"),
        cookies_from_browser="firefox",
    )
    opts = build_options(VideoSpec(), common)
    assert opts["paths"] == {"home": str(Path("/out"))}
    assert opts["outtmpl"]["default"] == "%(title).150B [%(id)s].%(ext)s"
    assert opts["windowsfilenames"] is True
    assert opts["noplaylist"] is True
    assert opts["download_archive"] == str(Path("/cfg/archive/video-mp4-best.txt"))
    assert opts["ffmpeg_location"] == str(Path("/ff"))
    assert opts["cookiesfrombrowser"] == ("firefox", None, None, None)


def test_cookie_file_wins_over_browser():
    common = CommonSpec(output_dir=Path("/out"), cookies_from_browser="chrome", cookie_file=Path("/c.txt"))
    opts = build_options(AudioSpec(), common)
    assert opts["cookiefile"] == str(Path("/c.txt"))
    assert "cookiesfrombrowser" not in opts


def test_no_archive_by_default():
    assert "download_archive" not in build_options(VideoSpec(), COMMON)


def test_filename_templates_are_valid_for_yt_dlp():
    """템플릿이 yt-dlp에서 실제로 기대한 파일명이 되는지 (네트워크 불필요)."""
    import yt_dlp

    info = {"title": 'a/b:c?"d', "id": "abcdefghijk", "ext": "mp4", "playlist_index": 7}
    with yt_dlp.YoutubeDL({"windowsfilenames": True, "quiet": True}) as ydl:
        for style, expected in [
            (FilenameStyle.TITLE, "a⧸b：c？＂d.mp4"),
            (FilenameStyle.TITLE_ID, "a⧸b：c？＂d [abcdefghijk].mp4"),
            (FilenameStyle.INDEX_TITLE, "007 - a⧸b：c？＂d.mp4"),
        ]:
            from ytd.core.options import FILENAME_TEMPLATES
            ydl.params["outtmpl"] = {"default": FILENAME_TEMPLATES[style]}
            assert ydl.prepare_filename(info) == expected

        ydl.params["outtmpl"] = {"default": FILENAME_TEMPLATES[FilenameStyle.INDEX_TITLE]}
        assert ydl.prepare_filename({**info, "playlist_index": None}) == "a⧸b：c？＂d.mp4"


def test_long_title_is_truncated_by_bytes():
    import yt_dlp
    from ytd.core.options import FILENAME_TEMPLATES

    info = {"title": "가" * 200, "id": "x" * 11, "ext": "mp3"}
    with yt_dlp.YoutubeDL({"outtmpl": {"default": FILENAME_TEMPLATES[FilenameStyle.TITLE]}, "quiet": True}) as ydl:
        name = ydl.prepare_filename(info)
    assert len(name.removesuffix(".mp3").encode("utf-8")) <= 150


def test_spec_slug_ignores_extras_but_separates_formats():
    from ytd.core.options import spec_slug
    assert spec_slug(VideoSpec()) == spec_slug(VideoSpec(subtitles=("ko",), embed_thumbnail=True))
    assert spec_slug(VideoSpec(quality=720)) != spec_slug(VideoSpec())
    assert spec_slug(AudioSpec()) == "audio-mp3-192"
    assert spec_slug(AudioSpec(format="flac", bitrate=320)) == spec_slug(AudioSpec(format="flac")) == "audio-flac"
    common = CommonSpec(output_dir=Path("/o"), archive_dir=Path("/a"))
    assert build_options(AudioSpec(), common)["download_archive"] != build_options(VideoSpec(), common)["download_archive"]


def test_windows_name_limit():
    from pathlib import Path
    from ytd.core.options import windows_name_limit
    assert windows_name_limit(Path("/x"), "darwin") is None
    short = windows_name_limit(Path("C:/Users/a/Downloads/ytd"), "win32")
    assert short == 259 - len(str(Path("C:/Users/a/Downloads/ytd"))) - 1 - 30
    assert windows_name_limit(Path("C:/" + "a" * 300), "win32") == 20
