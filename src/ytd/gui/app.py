from __future__ import annotations

import sys

from PySide6.QtCore import QObject
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from ytd import APP_NAME
from ytd.core import paths

from . import macos, theme
from .main_window import MainWindow


APP_DISPLAY_NAME = "유튜브 다운로더"


def _instance_key() -> str:
    """사용자별 실행 중 확인용 이름 (같은 PC의 다른 계정과는 겹치지 않게)."""
    import getpass
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    safe = "".join(c if c.isalnum() else "_" for c in user)
    return f"{APP_NAME}-single-instance-{safe}"


def notify_running_instance(key: str, timeout_ms: int = 500) -> bool:
    """이미 켜진 창이 있으면 앞으로 나오라고 알리고 True."""
    sock = QLocalSocket()
    sock.connectToServer(key)
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(b"show")
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


class SingleInstance(QObject):
    """두 번째 실행을 막고, 대신 기존 창을 앞으로 가져온다."""

    def __init__(self, key: str, parent: QObject | None = None):
        super().__init__(parent)
        self.window = None
        self.server = QLocalServer(self)
        QLocalServer.removeServer(key)  # 비정상 종료로 남은 소켓 파일 정리 (Linux/macOS)
        self.server.listen(key)
        self.server.newConnection.connect(self._on_connection)

    def _on_connection(self) -> None:
        while self.server.hasPendingConnections():
            conn = self.server.nextPendingConnection()
            conn.disconnected.connect(conn.deleteLater)
        w = self.window
        if w is not None:
            if w.isMinimized():
                w.showNormal()
            w.show()
            w.raise_()
            w.activateWindow()


def run(argv: list[str] | None = None) -> int:
    macos.set_app_name(APP_DISPLAY_NAME)  # QApplication보다 먼저 (Dock·메뉴 막대 이름)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    key = _instance_key()
    if notify_running_instance(key):
        return 0  # 이미 켜져 있음: 기존 창을 띄우고 끝낸다
    guard = SingleInstance(key, app)
    theme.install(app)
    icon = paths.asset("icon.png")
    if icon is not None:
        app.setWindowIcon(QIcon(str(icon)))

    ffmpeg = paths.find_ffmpeg()
    window = MainWindow(ffmpeg, queue_file=paths.queue_file(), settings_file=paths.settings_file())
    guard.window = window
    window.show()
    window.offer_restore()
    if getattr(sys, "frozen", False) and paths.running_from_zip():
        QMessageBox.warning(
            window, "압축을 먼저 풀어 주세요",
            "압축 파일 안에서 바로 실행했습니다.\n"
            "이렇게 실행하면 Windows가 필요한 파일(ffmpeg 등)을 도중에 지워서 "
            "처음 한두 개만 받아지고 그다음부터 실패합니다.\n\n"
            "zip 파일을 우클릭 → '모두 압축 풀기'로 푼 다음, 풀린 폴더의 ytd.exe를 실행하세요.")
    if ffmpeg is None:
        QMessageBox.warning(
            window, "ffmpeg 없음",
            "ffmpeg를 찾을 수 없어 다운로드할 수 없습니다.\n\n"
            "• macOS: brew install ffmpeg\n• Ubuntu: sudo apt install ffmpeg\n"
            "• Windows: 배포판을 다시 설치하세요 (ffmpeg 포함)")
    return app.exec()
