from __future__ import annotations

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from ytd import APP_NAME
from ytd.core import paths

from . import macos, theme
from .main_window import MainWindow


APP_DISPLAY_NAME = "유튜브 다운로더"


def run(argv: list[str] | None = None) -> int:
    macos.set_app_name(APP_DISPLAY_NAME)  # QApplication보다 먼저 (Dock·메뉴 막대 이름)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    theme.install(app)
    icon = paths.asset("icon.png")
    if icon is not None:
        app.setWindowIcon(QIcon(str(icon)))

    ffmpeg = paths.find_ffmpeg()
    window = MainWindow(ffmpeg, queue_file=paths.queue_file(), settings_file=paths.settings_file())
    window.show()
    window.offer_restore()
    if ffmpeg is None:
        QMessageBox.warning(
            window, "ffmpeg 없음",
            "ffmpeg를 찾을 수 없어 다운로드할 수 없습니다.\n\n"
            "• macOS: brew install ffmpeg\n• Ubuntu: sudo apt install ffmpeg\n"
            "• Windows: 배포판을 다시 설치하세요 (ffmpeg 포함)")
    return app.exec()
