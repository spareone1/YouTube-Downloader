import sys
from pathlib import Path

import pytest

from ytd.core import paths


@pytest.mark.parametrize("plat, key", [("win32", "win"), ("darwin", "mac"), ("linux", "linux")])
def test_platform_key(plat, key):
    assert paths.platform_key(plat) == key


def test_find_ffmpeg_prefers_bundled(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "ffmpeg.exe").write_bytes(b"")
    monkeypatch.setattr(paths, "bundled_ffmpeg_dirs", lambda platform=None: [bundle])
    monkeypatch.setattr(paths.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    assert paths.find_ffmpeg("win32") == bundle


def test_find_ffmpeg_falls_back_to_path(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "bundled_ffmpeg_dirs", lambda platform=None: [tmp_path / "missing"])
    monkeypatch.setattr(paths.shutil, "which", lambda name: str(Path("/usr/bin/ffmpeg")))
    assert paths.find_ffmpeg("linux") == Path("/usr/bin")


def test_find_ffmpeg_none(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "bundled_ffmpeg_dirs", lambda platform=None: [])
    monkeypatch.setattr(paths.shutil, "which", lambda name: None)
    assert paths.find_ffmpeg() is None


def test_pyinstaller_bundle_dir_comes_first(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.bundled_ffmpeg_dirs("darwin")[0] == tmp_path / "ffmpeg"


def test_dirs_are_named_after_app():
    assert paths.default_output_dir().name == "ytd"
    assert paths.config_dir().name == "ytd"
    assert paths.archive_dir().parent == paths.config_dir()


@pytest.mark.parametrize("raw, expected", [
    ("내 플레이리스트", "내 플레이리스트"),
    ('a/b\\c:d*e?f"g<h>i|j', "a_b_c_d_e_f_g_h_i_j"),
    ("끝에 점과 공백. . ", "끝에 점과 공백"),
    ("CON", "_CON"),
    ("nul.txt", "_nul.txt"),
    ("   ", "재생목록"),
    ("x" * 200, "x" * 80),
    ("탭\t과  여러   공백", "탭 과 여러 공백"),
])
def test_safe_folder_name(raw, expected):
    assert paths.safe_folder_name(raw) == expected


def test_js_runtimes_prefers_bundled_deno(tmp_path, monkeypatch):
    (tmp_path / "deno.exe").write_bytes(b"")
    monkeypatch.setattr(paths, "bundled_dirs", lambda kind, platform=None: [tmp_path])
    assert paths.js_runtimes("win32") == {"deno": {"path": str(tmp_path / "deno.exe")}}


def test_js_runtimes_falls_back_to_system(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "bundled_dirs", lambda kind, platform=None: [tmp_path / "none"])
    assert set(paths.js_runtimes("linux")) == {"deno", "node", "bun"}


def test_js_runtimes_option_is_valid_for_yt_dlp():
    import yt_dlp
    with yt_dlp.YoutubeDL({"js_runtimes": paths.js_runtimes(), "quiet": True}):
        pass


def test_running_from_zip_detects_explorer_temp():
    assert paths.running_from_zip(r"C:\Users\a\AppData\Local\Temp\Temp1_ytd-windows-x64.zip\ytd\ytd.exe")
    assert not paths.running_from_zip(r"C:\Users\a\Downloads\ytd-windows-x64\ytd\ytd.exe")
