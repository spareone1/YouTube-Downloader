"""설정 창."""
from __future__ import annotations

import dataclasses
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QRadioButton, QScrollArea, QVBoxLayout, QWidget,
)

from ytd import AUTHOR, REPO_URL, __version__
from ytd.core import paths
from ytd.core import settings as st
from ytd.core.options import FilenameStyle
from ytd.core.settings import Settings

from . import theme


def _label(text: str, role: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if role:
        lbl.setProperty("role", role)
    lbl.setWordWrap(wrap)
    return lbl


def _button(text: str, kind: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def _section(title: str, desc: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    v = QVBoxLayout(frame)
    v.setContentsMargins(18, 14, 18, 16)
    v.setSpacing(8)
    v.addWidget(_label(title, "section"))
    if desc:
        v.addWidget(_label(desc, "muted", wrap=True))
    return frame, v


def version_text() -> str:
    """설정 창에 보이는 버전·제작자 (문제 신고 때 알려 달라고 할 정보). 제작자를 누르면 GitHub 저장소."""
    import yt_dlp
    return (f"버전 {__version__} · yt-dlp {yt_dlp.version.__version__} · "
            f'제작 <a href="{REPO_URL}">{AUTHOR}</a>')


class _CheckSignals(QObject):
    done = Signal(bool, str)


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None, platform: str | None = None):
        super().__init__(parent)
        self.original = settings
        self.setWindowTitle("설정")
        self.resize(560, 680)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("root")
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 18, 20, 12)
        v.setSpacing(12)
        title = QLabel("설정")
        title.setObjectName("title")
        v.addWidget(title)

        # ---- 다운로드
        card, c = _section("다운로드")
        row = QHBoxLayout()
        row.addWidget(QLabel("동시에 받을 개수"))
        self.concurrent_combo = QComboBox()
        for n in (1, 2, 3):
            self.concurrent_combo.addItem(f"{n}개", n)
        self.concurrent_combo.setCurrentIndex(self.concurrent_combo.findData(settings.max_concurrent))
        self.concurrent_combo.setToolTip("많이 받을수록 빨라지지만, 너무 많으면 유튜브가 잠시 막을 수 있습니다.")
        row.addWidget(self.concurrent_combo)
        row.addStretch(1)
        c.addLayout(row)
        self.skip_check = QCheckBox("이미 받은 영상은 건너뛰기 (같은 형식일 때)")
        self.skip_check.setChecked(settings.skip_downloaded)
        c.addWidget(self.skip_check)
        row = QHBoxLayout()
        row.addWidget(QLabel("파일 이름"))
        self.filename_combo = QComboBox()
        self.filename_combo.addItem("제목.mp4", FilenameStyle.TITLE.value)
        self.filename_combo.addItem("제목 [영상ID].mp4", FilenameStyle.TITLE_ID.value)
        self.filename_combo.setCurrentIndex(max(0, self.filename_combo.findData(settings.filename_style)))
        self.filename_combo.setToolTip("제목이 같은 영상이 여러 개면 [영상ID]를 붙이는 쪽이 안전합니다.")
        row.addWidget(self.filename_combo)
        row.addStretch(1)
        c.addLayout(row)
        self.prefer_video_check = QCheckBox("재생목록 안의 영상 주소(watch?v=…&&list=…)는 그 영상만 받기")  # && = 글자 &
        self.prefer_video_check.setToolTip("끄면 재생목록 전체를 고르는 창이 뜹니다.")
        self.prefer_video_check.setChecked(settings.prefer_video_over_list)
        c.addWidget(self.prefer_video_check)
        v.addWidget(card)

        # ---- 자막
        card, c = _section("자막", "영상 형식에서 [자막]을 켰을 때 받을 언어입니다. 쉼표로 구분합니다 (예: ko,en,ja).")
        row = QHBoxLayout()
        row.addWidget(QLabel("언어"))
        self.subs_edit = QLineEdit(settings.subtitle_langs)
        self.subs_edit.setPlaceholderText("ko,en")
        row.addWidget(self.subs_edit, stretch=1)
        c.addLayout(row)
        self.auto_subs_check = QCheckBox("사람이 만든 자막이 없으면 자동 생성 자막 받기")
        self.auto_subs_check.setChecked(settings.auto_subtitles)
        c.addWidget(self.auto_subs_check)
        v.addWidget(card)

        # ---- 로그인 쿠키
        card, c = _section(
            "로그인 (쿠키)",
            "연령 제한·멤버십 영상처럼 로그인이 필요할 때만 쓰세요. 브라우저에 로그인된 YouTube 정보를 빌려 씁니다.")
        self.cookie_group = QButtonGroup(self)
        self.cookie_none = QRadioButton("사용 안 함")
        self.cookie_browser = QRadioButton("브라우저에서 가져오기")
        self.cookie_file_radio = QRadioButton("cookies.txt 파일")
        for b in (self.cookie_none, self.cookie_browser, self.cookie_file_radio):
            self.cookie_group.addButton(b)
        {"none": self.cookie_none, "browser": self.cookie_browser,
         "file": self.cookie_file_radio}[settings.cookies_mode].setChecked(True)

        c.addWidget(self.cookie_none)
        row = QHBoxLayout()
        row.addWidget(self.cookie_browser)
        self.browser_combo = QComboBox()
        for b in st.browsers_for_platform(platform):
            self.browser_combo.addItem(st.BROWSER_LABELS[b], b)
        idx = self.browser_combo.findData(settings.cookies_browser)
        self.browser_combo.setCurrentIndex(max(0, idx))
        row.addWidget(self.browser_combo)
        row.addStretch(1)
        c.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.cookie_file_radio)
        self.cookie_file_edit = QLineEdit(settings.cookies_file)
        self.cookie_file_edit.setPlaceholderText("cookies.txt 경로")
        row.addWidget(self.cookie_file_edit, stretch=1)
        browse = _button("찾아보기…")
        browse.clicked.connect(self._choose_cookie_file)
        row.addWidget(browse)
        c.addLayout(row)

        row = QHBoxLayout()
        self.check_btn = _button("쿠키 확인")
        self.check_btn.clicked.connect(self.check_cookies)
        row.addWidget(self.check_btn)
        self.check_label = _label("", "muted", wrap=True)
        row.addWidget(self.check_label, stretch=1)
        c.addLayout(row)
        c.addWidget(_label("· macOS에서 Chrome 계열은 키체인 접근 허용 창이 뜰 수 있습니다.\n"
                           "· Windows에서 Chrome·Edge는 브라우저를 완전히 닫아야 읽히는 경우가 많습니다. "
                           "안 되면 Firefox나 cookies.txt를 쓰세요.", "muted", wrap=True))
        v.addWidget(card)
        v.addStretch(1)

        scroll.setWidget(body)
        outer.addWidget(scroll, stretch=1)

        btns = QHBoxLayout()
        btns.setContentsMargins(20, 8, 20, 16)
        reset = _button("기본값으로", "ghost")
        reset.clicked.connect(self._reset)
        btns.addWidget(reset)
        self.licenses_btn = _button("오픈소스 라이선스", "ghost")
        self.licenses_btn.setToolTip("이 프로그램에 포함된 FFmpeg·Qt·yt-dlp 등의 라이선스와 소스 안내")
        self.licenses_btn.clicked.connect(self.open_licenses)
        btns.addWidget(self.licenses_btn)
        btns.addStretch(1)
        self.version_label = _label(version_text(), "muted")
        self.version_label.setTextFormat(Qt.TextFormat.RichText)
        self.version_label.setOpenExternalLinks(True)
        self.version_label.setToolTip(REPO_URL)
        btns.addWidget(self.version_label)
        btns.addSpacing(8)
        cancel = _button("취소")
        cancel.clicked.connect(self.reject)
        ok = _button("저장", "primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        outer.addLayout(btns)

        self.cookie_group.buttonToggled.connect(self._update_enabled)
        self._check_signals = _CheckSignals(self)
        self._check_signals.done.connect(self._on_check_done)
        self._update_enabled()

    # ------------------------------------------------------------------
    def cookies_mode(self) -> str:
        if self.cookie_browser.isChecked():
            return "browser"
        if self.cookie_file_radio.isChecked():
            return "file"
        return "none"

    def result_settings(self) -> Settings:
        return dataclasses.replace(
            self.original,
            max_concurrent=self.concurrent_combo.currentData(),
            skip_downloaded=self.skip_check.isChecked(),
            filename_style=self.filename_combo.currentData(),
            prefer_video_over_list=self.prefer_video_check.isChecked(),
            subtitle_langs=",".join(Settings(subtitle_langs=self.subs_edit.text()).subtitle_lang_list) or "ko,en",
            auto_subtitles=self.auto_subs_check.isChecked(),
            cookies_mode=self.cookies_mode(),
            cookies_browser=self.browser_combo.currentData(),
            cookies_file=self.cookie_file_edit.text().strip(),
        ).validated()

    def _update_enabled(self, *_):
        mode = self.cookies_mode()
        self.browser_combo.setEnabled(mode == "browser")
        self.cookie_file_edit.setEnabled(mode == "file")
        self.check_btn.setEnabled(mode != "none")
        self.check_label.setText("")

    def _reset(self) -> None:
        d = Settings()
        self.concurrent_combo.setCurrentIndex(self.concurrent_combo.findData(d.max_concurrent))
        self.skip_check.setChecked(d.skip_downloaded)
        self.filename_combo.setCurrentIndex(self.filename_combo.findData(d.filename_style))
        self.prefer_video_check.setChecked(d.prefer_video_over_list)
        self.subs_edit.setText(d.subtitle_langs)
        self.auto_subs_check.setChecked(d.auto_subtitles)
        self.cookie_none.setChecked(True)

    def open_licenses(self) -> None:
        d = paths.licenses_dir()
        if d is None:
            return
        notice = d / "THIRD_PARTY_NOTICES.txt"
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(notice if notice.exists() else d)))

    def _choose_cookie_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "cookies.txt 선택", str(Path.home()),
                                              "텍스트 파일 (*.txt);;모든 파일 (*)")
        if path:
            self.cookie_file_edit.setText(path)
            self.cookie_file_radio.setChecked(True)

    def check_cookies(self) -> None:
        mode = self.cookies_mode()
        if mode == "file":
            ok, msg = st.check_cookie_file(Path(self.cookie_file_edit.text().strip()).expanduser())
            self._on_check_done(ok, msg)
            return
        if mode == "browser":
            browser = self.browser_combo.currentData()
            self.check_btn.setEnabled(False)
            self.check_label.setText("확인하는 중…")
            sig = self._check_signals

            def work():
                ok, msg = st.check_browser_cookies(browser)
                try:
                    sig.done.emit(ok, msg)
                except RuntimeError:
                    pass  # 창이 이미 닫힘

            threading.Thread(target=work, daemon=True).start()

    def _on_check_done(self, ok: bool, msg: str) -> None:
        self.check_btn.setEnabled(self.cookies_mode() != "none")
        self.check_label.setText(("✓ " if ok else "✗ ") + msg)
        t = theme.current()
        self.check_label.setStyleSheet(f"color: {t.success if ok else t.danger};")
