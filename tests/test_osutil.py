from pathlib import Path

from ytd.core.osutil import reveal_commands


def test_windows_uses_explorer_select_as_single_string():
    cmds = reveal_commands(Path(r"C:\Users\me\Downloads\ytd\a b.mp4"), "win32")
    assert cmds == ['explorer /select,"C:\\Users\\me\\Downloads\\ytd\\a b.mp4"']


def test_mac_uses_open_reveal():
    assert reveal_commands(Path("/Users/me/a.mp3"), "darwin") == [["open", "-R", "/Users/me/a.mp3"]]


def test_linux_tries_dbus_then_folder(tmp_path):
    f = tmp_path / "한글 파일.mp3"
    cmds = reveal_commands(f, "linux")
    assert cmds[0][0] == "dbus-send"
    assert cmds[0][-2].startswith("array:string:file://") and "%ED%95%9C" in cmds[0][-2]  # URI 인코딩
    assert cmds[1] == ["xdg-open", str(tmp_path)]
