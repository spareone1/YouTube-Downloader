import subprocess
import sys

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS 전용")
def test_dev_mode_app_name_replaces_python():
    # 메인 번들 정보는 프로세스마다 하나라 별도 프로세스에서 확인
    code = (
        "from ytd.gui import macos\n"
        "assert macos.set_app_name('유튜브 다운로더')\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "print(macos.current_app_name())\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                         env={"QT_QPA_PLATFORM": "offscreen", "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().splitlines()[-1] == "유튜브 다운로더"


def test_noop_when_frozen_or_not_mac(monkeypatch):
    from ytd.gui import macos
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert macos.set_app_name("x") is False
