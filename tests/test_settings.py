import json

import pytest

from ytd.core import settings as st
from ytd.core.settings import Settings


def test_roundtrip(tmp_path):
    f = tmp_path / "cfg" / "settings.json"
    s = Settings(output_dir="/x/한글", mode="audio", video_quality=720, audio_format="flac", max_concurrent=3,
                 skip_downloaded=False, filename_style="title_id", cookies_mode="browser", cookies_browser="whale",
                 subtitle_langs="ja, en", window_geometry="AAA=")
    st.save(f, s)
    assert st.load(f) == s


def test_missing_or_broken_file_gives_defaults(tmp_path):
    assert st.load(tmp_path / "nope.json") == Settings()
    bad = tmp_path / "bad.json"
    bad.write_text("{ not json")
    assert st.load(bad) == Settings()
    bad.write_text("[1, 2]")
    assert st.load(bad) == Settings()
    assert st.load(None) == Settings()


def test_invalid_values_are_fixed_and_unknown_keys_ignored(tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({
        "mode": "both", "video_quality": 999, "video_container": "avi", "audio_format": "aac",
        "audio_bitrate": 256, "max_concurrent": 10, "filename_style": "weird", "cookies_mode": "x",
        "cookies_browser": "netscape", "skip_downloaded": "yes", "output_dir": 5,
        "from_future_version": True, "video_subtitles": True,
    }))
    s = st.load(f)
    d = Settings()
    for name in ("mode", "video_quality", "video_container", "audio_format", "audio_bitrate", "max_concurrent",
                 "filename_style", "cookies_mode", "cookies_browser", "skip_downloaded", "output_dir"):
        assert getattr(s, name) == getattr(d, name), name
    assert s.video_subtitles is True  # 올바른 값은 유지


def test_quality_best_and_int_are_valid():
    assert Settings(video_quality="best").validated().video_quality == "best"
    assert Settings(video_quality=1080).validated().video_quality == 1080


@pytest.mark.parametrize("raw, expected", [("ko,en", ("ko", "en")), (" ja , en ", ("ja", "en")),
                                           ("ko en", ("ko", "en")), ("", ())])
def test_subtitle_lang_list(raw, expected):
    assert Settings(subtitle_langs=raw).subtitle_lang_list == expected


def test_browsers_per_platform():
    assert "safari" in st.browsers_for_platform("darwin")
    assert "safari" not in st.browsers_for_platform("win32")
    assert st.browsers_for_platform("win32")[:2] == ("chrome", "edge")


def test_check_cookie_file(tmp_path):
    ok, msg = st.check_cookie_file(tmp_path / "none.txt")
    assert not ok and "찾을 수 없" in msg
    bad = tmp_path / "bad.txt"
    bad.write_text("hello")
    ok, msg = st.check_cookie_file(bad)
    assert not ok and "형식" in msg
    no_yt = tmp_path / "other.txt"
    no_yt.write_text("# Netscape HTTP Cookie File\n.example.com\tTRUE\t/\tTRUE\t0\ta\tb\n")
    ok, msg = st.check_cookie_file(no_yt)
    assert not ok and "YouTube 쿠키가 없" in msg
    good = tmp_path / "cookies.txt"
    good.write_text("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx\n"
                    ".youtube.com\tTRUE\t/\tTRUE\t0\tPREF\ty\n")
    ok, msg = st.check_cookie_file(good)
    assert ok and "2개" in msg
