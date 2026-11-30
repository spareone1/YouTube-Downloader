"""메인 창: URL 입력 · 형식 선택 · 저장 위치 · 대기열."""
from __future__ import annotations

from pathlib import Path

import dataclasses

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from ytd import __version__
from ytd.core import engine, osutil, paths, queue_store, url_list
from ytd.core import settings as st
from ytd.core.errors import UserError
from ytd.core.queue_store import StoredItem
from ytd.core.options import (
    AUDIO_BITRATES, AUDIO_FORMATS, LOSSY_AUDIO, NO_THUMBNAIL_AUDIO, VIDEO_CONTAINERS, VIDEO_QUALITIES,
    AudioSpec, CommonSpec, FilenameStyle, Spec, VideoSpec, spec_slug,
)

from .delegates import ProgressDelegate, QueueView, StatusDelegate, TextDelegate, TitleDelegate
from .dialogs import PlaylistDialog, SummaryDialog, is_unavailable
from .info import FetchFn, InfoFetcher, ThumbnailLoader, youtube_thumbnail_url
from .settings_dialog import SettingsDialog
from .queue_model import COL_FORMAT, COL_PROGRESS, COL_STATUS, COL_TITLE, FINISHED, InfoState, QueueItem, \
    QueueModel, Status
from .workers import DownloadFn, DownloadManager

CONFIRM_LARGE_ADD = 50
RETRYABLE = {Status.FAILED, Status.CANCELLED}
ACTIVE = {Status.PENDING, Status.RUNNING}


def _label(text: str, role: str | None = None) -> QLabel:
    lbl = QLabel(text)
    if role:
        lbl.setProperty("role", role)
    return lbl


def _button(text: str, kind: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    v = QVBoxLayout(frame)
    v.setContentsMargins(18, 16, 18, 16)
    v.setSpacing(10)
    return frame, v


def _field(label: str, widget: QWidget) -> QWidget:
    """작은 회색 라벨 + 입력 위젯을 가로로 묶는다."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    h.addWidget(_label(label, "field"))
    h.addWidget(widget)
    return w


class MainWindow(QMainWindow):
    def __init__(self, ffmpeg: Path | None, download_fn: DownloadFn = engine.download,
                 archive_dir: Path | None = None, confirm=None,
                 fetch_fn: FetchFn = engine.fetch_info, load_thumbnails: bool = True,
                 queue_file: Path | None = None, settings_file: Path | None = None):
        super().__init__()
        self.ffmpeg = ffmpeg
        # 테스트에서 대화상자를 대신할 수 있게 주입 가능하게 둔다
        self._confirm = confirm or self._ask_yes_no
        self.setWindowTitle(f"유튜브 다운로더 {__version__}")
        self.resize(980, 760)
        self.setMinimumSize(760, 600)
        self.setAcceptDrops(True)

        self.settings_file = settings_file
        self.settings = st.load(settings_file)
        self._archive_dir = archive_dir if archive_dir is not None else paths.archive_dir()

        self.model = QueueModel(self)
        self.manager = DownloadManager(
            self.model,
            CommonSpec(output_dir=paths.default_output_dir(), archive_dir=self._archive_dir,
                       ffmpeg_location=ffmpeg, js_runtimes=paths.js_runtimes()),
            download_fn=download_fn,
            parent=self,
        )
        self.manager.all_finished.connect(self._on_all_finished)
        self.info = InfoFetcher(self.manager.base_common, fetch_fn, self)
        self.info.done.connect(self._on_info_done)
        self.info.failed.connect(self._on_info_failed)
        self.thumbs = ThumbnailLoader(self) if load_thumbnails else None
        if self.thumbs is not None:
            self.thumbs.loaded.connect(self._on_thumb_loaded)
        self._thumb_targets: dict[str, set[int]] = {}  # 썸네일 URL → 기다리는 항목들
        self._playlist_queue: list[int] = []  # 선택 창을 띄울 재생목록 항목 (차례로)
        self.playlist_dialog: PlaylistDialog | None = None
        self.summary_dialog: SummaryDialog | None = None
        self._summarized: set[int] = set()  # 이미 요약 창에 보고한 항목
        # 끝나지 않은 대기열 저장 (갑자기 꺼져도 다음 실행 때 복원)
        self.queue_file = queue_file
        self._closing = False
        self._save_timer = QTimer(self, singleShot=True, interval=1000)
        self._save_timer.timeout.connect(self.save_queue)
        self.model.dataChanged.connect(self._refresh_state)
        self.model.rowsInserted.connect(self._refresh_state)
        self.model.rowsRemoved.connect(self._refresh_state)
        for sig in (self.model.dataChanged, self.model.rowsInserted, self.model.rowsRemoved):
            sig.connect(self._schedule_save)

        root = QWidget(self)
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(14)
        layout.addLayout(self._build_header())
        layout.addWidget(self._build_url_card())
        layout.addWidget(self._build_options_card())
        layout.addWidget(self._build_queue_card(), stretch=1)
        self.setCentralWidget(root)

        self._parse_timer = QTimer(self, singleShot=True, interval=200)
        self._parse_timer.timeout.connect(self._update_parse_label)
        self.url_edit.textChanged.connect(self._parse_timer.start)
        # 형식이 바뀌면 중복 판단도 바뀐다
        self.mode_group.buttonToggled.connect(self._parse_timer.start)
        for combo in (self.quality_combo, self.container_combo, self.audio_format_combo, self.bitrate_combo):
            combo.currentIndexChanged.connect(self._parse_timer.start)

        settings_sc = QShortcut(QKeySequence.StandardKey.Preferences, self)
        settings_sc.activated.connect(self.open_settings)

        self._restore_ui(self.settings)
        self.apply_settings(self.settings)
        self._on_mode_changed()
        self._on_audio_format_changed()
        self._update_parse_label()
        self._refresh_state()

    # ------------------------------------------------------------------ UI 구성
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        title = QLabel("유튜브 다운로더")
        title.setObjectName("title")
        row.addWidget(title)
        row.addSpacing(10)
        row.addWidget(_label("영상과 음원을 한 번에 받기", "muted"), alignment=Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        self.settings_btn = _button("⚙  설정", "ghost")
        self.settings_btn.setToolTip("설정 (동시 다운로드, 파일 이름, 자막, 로그인 쿠키)")
        self.settings_btn.clicked.connect(self.open_settings)
        row.addWidget(self.settings_btn)
        return row

    def _build_url_card(self) -> QWidget:
        card, v = _card()
        top = QHBoxLayout()
        top.addWidget(_label("URL 추가", "section"))
        top.addSpacing(8)
        top.addWidget(_label("한 줄에 하나 · 재생목록도 가능 · .txt 파일을 끌어다 놓아도 됩니다", "muted"))
        top.addStretch(1)
        v.addLayout(top)

        self.url_edit = QPlainTextEdit()
        self.url_edit.setPlaceholderText(
            "https://youtu.be/...\nhttps://www.youtube.com/watch?v=...\n# 으로 시작하는 줄은 무시합니다")
        self.url_edit.setFixedHeight(100)
        self.url_edit.setAcceptDrops(False)  # 드롭은 창 전체에서 처리
        v.addWidget(self.url_edit)

        row = QHBoxLayout()
        self.parse_label = _label("", "muted")
        self.parse_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.parse_label, stretch=1)
        self.load_btn = _button("파일에서 불러오기…", "ghost")
        self.load_btn.clicked.connect(self._choose_url_file)
        self.clear_input_btn = _button("입력 지우기", "ghost")
        self.clear_input_btn.clicked.connect(self.url_edit.clear)
        self.add_btn = _button("목록에 추가", "primary")
        self.add_btn.clicked.connect(self.add_from_input)
        for b in (self.load_btn, self.clear_input_btn):
            row.addWidget(b)
        row.addSpacing(4)
        row.addWidget(self.add_btn)
        v.addLayout(row)
        return card

    def _build_options_card(self) -> QWidget:
        card, v = _card()
        v.setSpacing(12)

        row = QHBoxLayout()
        row.setSpacing(16)
        # 영상 / 음원 전환 (세그먼트 버튼)
        seg = QFrame()
        seg.setObjectName("segment")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(3, 3, 3, 3)
        sh.setSpacing(2)
        self.video_mode_btn = _button("영상", "segment")
        self.audio_mode_btn = _button("음원", "segment")
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for b in (self.video_mode_btn, self.audio_mode_btn):
            b.setCheckable(True)
            self.mode_group.addButton(b)
            sh.addWidget(b)
        self.video_mode_btn.setChecked(True)
        self.mode_group.buttonToggled.connect(self._on_mode_changed)
        row.addWidget(seg)

        # 영상 옵션
        self.video_row = QWidget()
        vr = QHBoxLayout(self.video_row)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(14)
        self.quality_combo = QComboBox()
        self.quality_combo.addItem("최고", "best")
        for q in VIDEO_QUALITIES:
            self.quality_combo.addItem(f"{q}p", q)
        self.container_combo = QComboBox()
        for c in VIDEO_CONTAINERS:
            self.container_combo.addItem(c, c)
        self.container_combo.setToolTip("mp4: 어디서나 재생 (H.264 우선)\nmkv: 최신 코덱 허용 (같은 화질에 용량 작음)")
        self.subs_check = QCheckBox("자막 (한·영)")
        self.video_thumb_check = QCheckBox("썸네일 삽입")
        vr.addWidget(_field("화질", self.quality_combo))
        vr.addWidget(_field("형식", self.container_combo))
        vr.addWidget(self.subs_check)
        vr.addWidget(self.video_thumb_check)
        vr.addStretch(1)

        # 음원 옵션
        self.audio_row = QWidget()
        ar = QHBoxLayout(self.audio_row)
        ar.setContentsMargins(0, 0, 0, 0)
        ar.setSpacing(14)
        self.audio_format_combo = QComboBox()
        for f in AUDIO_FORMATS:
            self.audio_format_combo.addItem(f, f)
        self.audio_format_combo.currentIndexChanged.connect(self._on_audio_format_changed)
        self.bitrate_combo = QComboBox()
        for b in AUDIO_BITRATES:
            self.bitrate_combo.addItem(f"{b}kbps", b)
        self.bitrate_combo.setCurrentIndex(AUDIO_BITRATES.index(192))
        self.art_check = QCheckBox("앨범 아트 삽입")
        self.art_check.setChecked(True)
        ar.addWidget(_field("포맷", self.audio_format_combo))
        ar.addWidget(_field("음질", self.bitrate_combo))
        ar.addWidget(self.art_check)
        ar.addStretch(1)

        self.option_stack = QStackedWidget()
        self.option_stack.addWidget(self.video_row)
        self.option_stack.addWidget(self.audio_row)
        row.addWidget(self.option_stack, stretch=1)
        v.addLayout(row)

        out = QHBoxLayout()
        out.setSpacing(8)
        out.addWidget(_label("저장 위치", "field"))
        self.output_edit = QLineEdit(str(paths.default_output_dir()))
        out.addWidget(self.output_edit, stretch=1)
        browse = _button("변경…")
        browse.clicked.connect(self._choose_output_dir)
        out.addWidget(browse)
        v.addLayout(out)
        return card

    def _build_queue_card(self) -> QWidget:
        card, v = _card()
        v.setContentsMargins(0, 14, 0, 14)

        head = QHBoxLayout()
        head.setContentsMargins(18, 0, 14, 0)
        head.addWidget(_label("대기열", "section"))
        self.count_badge = _label("0", "badge")
        head.addWidget(self.count_badge)
        head.addStretch(1)
        self.cancel_btn = _button("선택 취소", "ghost")
        self.cancel_btn.clicked.connect(self.cancel_selected)
        self.clear_done_btn = _button("끝난 항목 지우기", "ghost")
        self.clear_done_btn.clicked.connect(self.clear_finished)
        head.addWidget(self.cancel_btn)
        head.addWidget(self.clear_done_btn)
        v.addLayout(head)

        self.table = QueueView()
        self.table.setModel(self.model)
        self.table.setItemDelegateForColumn(COL_TITLE, TitleDelegate(self.table))
        self.table.setItemDelegateForColumn(COL_FORMAT, TextDelegate(self.table))
        self.table.setItemDelegateForColumn(COL_PROGRESS, ProgressDelegate(self.table))
        self.table.setItemDelegateForColumn(COL_STATUS, StatusDelegate(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setMouseTracking(True)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(62)
        self.table.setWordWrap(False)
        h = self.table.horizontalHeader()
        h.setHighlightSections(False)
        h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        h.setSectionResizeMode(COL_TITLE, QHeaderView.ResizeMode.Stretch)
        for col, width in ((COL_FORMAT, 110), (COL_PROGRESS, 230), (COL_STATUS, 150)):
            h.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        self.table.doubleClicked.connect(self._open_item_file)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        for keys in (QKeySequence.StandardKey.Delete, QKeySequence(Qt.Key.Key_Backspace)):
            sc = QShortcut(keys, self.table)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(self.remove_selected)
        self.table.selectionModel().selectionChanged.connect(self._refresh_state)
        v.addWidget(self.table, stretch=1)

        foot = QHBoxLayout()
        foot.setContentsMargins(18, 0, 18, 0)
        self.summary_label = _label("", "muted")
        foot.addWidget(self.summary_label, stretch=1)
        self.open_folder_btn = _button("폴더 열기")
        self.open_folder_btn.clicked.connect(self._open_output_dir)
        self.start_btn = _button("다운로드 시작", "primary")
        self.start_btn.setMinimumWidth(150)
        self.start_btn.clicked.connect(self.start_downloads)
        foot.addWidget(self.open_folder_btn)
        foot.addWidget(self.start_btn)
        v.addLayout(foot)
        return card

    # ------------------------------------------------------------------ 상태
    def current_spec(self) -> Spec:
        if self.video_mode_btn.isChecked():
            return VideoSpec(
                quality=self.quality_combo.currentData(),
                container=self.container_combo.currentData(),
                subtitles=self.settings.subtitle_lang_list if self.subs_check.isChecked() else (),
                auto_subtitles=self.settings.auto_subtitles,
                embed_thumbnail=self.video_thumb_check.isChecked(),
            )
        return AudioSpec(
            format=self.audio_format_combo.currentData(),
            bitrate=self.bitrate_combo.currentData(),
            embed_thumbnail=self.art_check.isChecked() and self.art_check.isEnabled(),
        )

    def output_dir(self) -> Path:
        text = self.output_edit.text().strip()
        return Path(text).expanduser() if text else paths.default_output_dir()

    def _on_mode_changed(self, *_):
        video = self.video_mode_btn.isChecked()
        self.option_stack.setCurrentWidget(self.video_row if video else self.audio_row)

    def _on_audio_format_changed(self, *_):
        f = self.audio_format_combo.currentData()
        self.bitrate_combo.setEnabled(f in LOSSY_AUDIO)
        self.art_check.setEnabled(f not in NO_THUMBNAIL_AUDIO)

    def _update_parse_label(self):
        text = self.url_edit.toPlainText()
        if not text.strip():
            self.parse_label.setText("")
            self.parse_label.setToolTip("")
            return
        r = url_list.parse_text(text, self.model.keys(spec_slug(self.current_spec())),
                                self.settings.prefer_video_over_list)
        self.parse_label.setText(r.summary)
        self.parse_label.setToolTip(
            "\n".join(f"{n}번째 줄: {line}" for n, line in r.invalid[:30]) if r.invalid else "")

    def _refresh_state(self, *_):
        c = self.model.counts()
        pending, running = c[Status.PENDING], c[Status.RUNNING]
        has_video = self.model.next_pending() is not None
        self.start_btn.setEnabled(has_video and not self.manager.running and self.ffmpeg is not None)
        self.start_btn.setText("받는 중…" if self.manager.running else "다운로드 시작")
        self.cancel_btn.setEnabled(any(
            self.model.items[i.row()].status in (Status.PENDING, Status.RUNNING)
            for i in self.table.selectionModel().selectedRows()))
        self.clear_done_btn.setEnabled(any(it.status in FINISHED for it in self.model.items))
        self.count_badge.setText(str(len(self.model.items)))
        if self.model.items:
            parts = [("대기", pending), ("받는 중", running), ("완료", c[Status.DONE]),
                     ("건너뜀", c[Status.SKIPPED]), ("실패", c[Status.FAILED]), ("취소", c[Status.CANCELLED])]
            self.summary_label.setText("   ".join(f"{name} {n}" for name, n in parts if n))
        else:
            self.summary_label.setText("")

    # ------------------------------------------------------------------ 동작
    def add_from_input(self) -> int:
        """입력 칸의 URL을 대기열에 넣는다. 추가된 개수를 돌려준다."""
        r = url_list.parse_text(self.url_edit.toPlainText(), self.model.keys(spec_slug(self.current_spec())),
                                self.settings.prefer_video_over_list)
        if not r.items:
            if r.invalid:
                self._warn("유튜브 주소를 찾지 못했습니다.\n\n" +
                           "\n".join(f"{n}번째 줄: {line}" for n, line in r.invalid[:10]))
            elif r.duplicates:
                self.parse_label.setText("이미 같은 형식으로 대기열에 있는 영상입니다.")
            return 0
        if len(r.items) >= CONFIRM_LARGE_ADD and not self._confirm(
                "많은 항목 추가", f"{len(r.items)}개를 대기열에 추가할까요?"):
            return 0

        spec, out = self.current_spec(), self.output_dir()
        new = [QueueItem(url=p.url, key=p.key, kind=p.kind, spec=spec, output_dir=out) for p in r.items]
        self.model.add_items(new)
        for item in new:
            self._request_info(item)
        # 잘못된 줄만 입력 칸에 남겨서 고칠 수 있게 한다
        self.url_edit.setPlainText("\n".join(line for _, line in r.invalid))
        self.manager.kick()
        return len(r.items)

    def load_url_file(self, path: Path) -> None:
        try:
            text = url_list.read_text_file(path)
        except OSError as e:
            self._warn(f"파일을 읽지 못했습니다.\n{e}")
            return
        current = self.url_edit.toPlainText().rstrip()
        self.url_edit.setPlainText((current + "\n" if current else "") + text.strip())

    def start_downloads(self) -> None:
        if self.ffmpeg is None:
            self._warn("ffmpeg를 찾을 수 없어 다운로드할 수 없습니다.")
            return
        self.manager.start()
        self._refresh_state()

    def selected_items(self) -> list[QueueItem]:
        rows = sorted(i.row() for i in self.table.selectionModel().selectedRows())
        return [self.model.items[r] for r in rows]

    def cancel_selected(self) -> None:
        self.manager.cancel({it.id for it in self.selected_items()})

    def retry_selected(self) -> None:
        self.retry_ids([it.id for it in self.selected_items()])

    def retry_ids(self, ids: list[int]) -> None:
        items = [it for it in (self.model.get(i) for i in ids) if it is not None and it.status in RETRYABLE]
        for it in items:
            self._summarized.discard(it.id)
            self.model.update_item(it.id, status=Status.PENDING, error=None, percent=None, stage="")
            if it.info_state == InfoState.ERROR:
                self._request_info(it, force=True)
        if items and self.ffmpeg is not None:
            self.start_downloads()

    def remove_selected(self) -> None:
        """선택 항목을 목록에서 뺀다. 받는 중이면 취소하고 뺀다."""
        items = self.selected_items()
        self.manager.cancel({it.id for it in items if it.status == Status.RUNNING})
        self.model.remove_ids({it.id for it in items})

    def copy_urls(self) -> None:
        QApplication.clipboard().setText("\n".join(it.url for it in self.selected_items()))

    def open_in_browser(self) -> None:
        for it in self.selected_items()[:10]:
            QDesktopServices.openUrl(QUrl(it.url))

    def open_file(self) -> None:
        items = self.selected_items()
        if items and items[0].filepath and items[0].filepath.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(items[0].filepath)))

    def reveal_file(self) -> None:
        items = self.selected_items()
        if items and items[0].filepath:
            osutil.reveal_file(items[0].filepath)

    def show_error_detail(self) -> None:
        items = [it for it in self.selected_items() if it.error is not None]
        if not items:
            return
        it = items[0]
        box = QMessageBox(QMessageBox.Icon.Warning, "오류 자세히", it.error.message, parent=self)
        box.setInformativeText(it.title or it.url)
        box.setDetailedText(it.error.detail)
        box.exec()

    def context_actions(self, items: list[QueueItem]) -> list[tuple[str, object] | None]:
        """우클릭 메뉴 항목. None은 구분선."""
        acts: list[tuple[str, object] | None] = []
        single = items[0] if len(items) == 1 else None
        if single and single.status == Status.DONE and single.filepath:
            acts += [("파일 열기", self.open_file), ("파일 위치 열기", self.reveal_file), None]
        if any(it.status in RETRYABLE for it in items):
            acts.append(("다시 시도", self.retry_selected))
        if any(it.status in ACTIVE for it in items):
            acts.append(("취소", self.cancel_selected))
        if single and single.error is not None:
            acts.append(("오류 자세히 보기", self.show_error_detail))
        if acts and acts[-1] is not None:
            acts.append(None)
        acts.append(("URL 복사", self.copy_urls))
        acts.append(("브라우저에서 열기", self.open_in_browser))
        acts += [None, ("목록에서 제거", self.remove_selected)]
        return acts

    def _show_context_menu(self, pos) -> None:
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        if not self.table.selectionModel().isRowSelected(index.row()):
            self.table.selectRow(index.row())
        menu = QMenu(self)
        for entry in self.context_actions(self.selected_items()):
            if entry is None:
                menu.addSeparator()
            else:
                text, fn = entry
                menu.addAction(text).triggered.connect(lambda _=False, f=fn: f())
        menu.exec(self.table.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ 정보 · 썸네일
    def _request_info(self, item: QueueItem, force: bool = False) -> None:
        self.model.update_item(item.id, info_state=InfoState.LOADING)
        if item.video_id:
            self._request_thumb(item.id, youtube_thumbnail_url(item.video_id))
        self.info.fetch(item.key, item.url, force=force)

    def _request_thumb(self, item_id: int, url: str) -> None:
        if self.thumbs is None or item_id in self.model.thumbs:
            return
        self._thumb_targets.setdefault(url, set()).add(item_id)
        self.thumbs.request(url)

    def _on_thumb_loaded(self, url: str, pixmap) -> None:
        for item_id in self._thumb_targets.pop(url, ()):
            self.model.set_thumb(item_id, pixmap)

    def _on_info_done(self, key: str, info: engine.VideoInfo) -> None:
        for it in [i for i in self.model.items if i.key == key and i.info_state == InfoState.LOADING]:
            changes = dict(info_state=InfoState.DONE, uploader=info.uploader, duration=info.duration,
                           entries=info.entries)
            if not it.title:
                changes["title"] = info.title
            self.model.update_item(it.id, **changes)
            thumb = info.thumbnail or (youtube_thumbnail_url(info.entries[0].id) if info.entries else None)
            if thumb:
                self._request_thumb(it.id, thumb)
            if it.kind in ("playlist", "channel"):
                self._playlist_queue.append(it.id)
        self._show_next_playlist_dialog()

    # ------------------------------------------------------------------ 재생목록 선택
    def _show_next_playlist_dialog(self) -> None:
        if self.playlist_dialog is not None:
            return  # 하나씩 차례로
        while self._playlist_queue:
            item = self.model.get(self._playlist_queue.pop(0))
            if item is None or item.status != Status.PENDING:
                continue
            if not item.entries:
                self.model.update_item(item.id, status=Status.FAILED, error=UserError(
                    "재생목록에 받을 수 있는 영상이 없습니다.", "empty playlist"))
                continue
            dlg = PlaylistDialog(item.display_title, item.entries, self)
            dlg.folder_check.setChecked(self.settings.playlist_folder)
            dlg.accepted.connect(lambda d=dlg, i=item.id: self._on_playlist_accepted(i, d))
            dlg.rejected.connect(lambda i=item.id: self.model.remove_ids({i}))
            dlg.finished.connect(self._on_playlist_dialog_finished)
            self.playlist_dialog = dlg
            dlg.open()
            return

    def _on_playlist_accepted(self, item_id: int, dlg: PlaylistDialog) -> None:
        self.settings = dataclasses.replace(self.settings, playlist_folder=dlg.make_folder)
        self.expand_playlist(item_id, dlg.selected(), dlg.make_folder)

    def _on_playlist_dialog_finished(self, *_):
        if self.playlist_dialog is not None:
            self.playlist_dialog.deleteLater()
        self.playlist_dialog = None
        QTimer.singleShot(0, self._show_next_playlist_dialog)

    def expand_playlist(self, item_id: int, selected: list[tuple[int, engine.VideoInfo]], make_folder: bool) -> int:
        """재생목록 항목을 고른 영상들로 바꾼다. 추가된 개수를 돌려준다."""
        pl = self.model.get(item_id)
        if pl is None:
            return 0
        out = pl.output_dir / paths.safe_folder_name(pl.title or "재생목록") if make_folder else pl.output_dir
        existing = self.model.keys(spec_slug(pl.spec))
        width = max(3, len(str(len(pl.entries))))
        new = []
        for n, e in selected:
            key = f"v:{e.id}"
            if not e.id or key in existing or is_unavailable(e):
                continue
            existing.add(key)
            new.append(QueueItem(
                url=f"https://www.youtube.com/watch?v={e.id}", key=key, spec=pl.spec, output_dir=out,
                title=e.title, uploader=e.uploader or pl.uploader, duration=e.duration,
                info_state=InfoState.DONE, filename_prefix=f"{n:0{width}d} - " if make_folder else ""))
        self.model.remove_ids({item_id})
        self.model.add_items(new)
        for it in new:
            self._request_thumb(it.id, youtube_thumbnail_url(it.video_id))
        self.manager.kick()
        return len(new)

    def _on_info_failed(self, key: str, error) -> None:
        for it in [i for i in self.model.items if i.key == key and i.info_state == InfoState.LOADING]:
            changes: dict = {"info_state": InfoState.ERROR}
            if it.status == Status.PENDING:  # 받아봐야 실패할 것이므로 미리 실패 처리
                changes.update(status=Status.FAILED, error=error)
            self.model.update_item(it.id, **changes)

    def clear_finished(self) -> None:
        self.model.remove_ids({it.id for it in self.model.items if it.status in FINISHED})

    def _on_all_finished(self) -> None:
        self._refresh_state()
        # 지난 요약 이후 끝난 모든 항목 (정보 단계에서 실패해 다운로드까지 안 간 것도 포함)
        run = [it for it in self.model.items if it.status in FINISHED and it.id not in self._summarized]
        self._summarized.update(it.id for it in run)
        if len(run) >= 2 or any(it.status == Status.FAILED for it in run):
            if self.summary_dialog is not None:
                self.summary_dialog.close()
            self.summary_dialog = SummaryDialog(run, self)
            self.summary_dialog.retry_requested.connect(self.retry_ids)
            self.summary_dialog.open_folder_requested.connect(self._open_output_dir)
            self.summary_dialog.show()
        c = self.model.counts()
        self.summary_label.setText(
            f"모두 끝났습니다 · 완료 {c[Status.DONE]} · 건너뜀 {c[Status.SKIPPED]} · 실패 {c[Status.FAILED]}")
        QApplication.alert(self)  # 창이 뒤에 있으면 작업 표시줄/Dock에서 알림

    # ------------------------------------------------------------------ 파일/폴더
    def _choose_url_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "URL 목록 파일", str(Path.home()),
                                              "텍스트 파일 (*.txt);;모든 파일 (*)")
        if path:
            self.load_url_file(Path(path))

    def _choose_output_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "저장 위치", str(self.output_dir()))
        if d:
            self.output_edit.setText(d)

    def _open_output_dir(self) -> None:
        d = self.output_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def _open_item_file(self, index) -> None:
        item = self.model.items[index.row()]
        if item.status == Status.DONE and item.filepath and item.filepath.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.filepath)))
        elif item.status in RETRYABLE and item.error is not None:
            self.show_error_detail()

    def dragEnterEvent(self, e: QDragEnterEvent) -> None:
        md = e.mimeData()
        if md.hasUrls() or md.hasText():
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent) -> None:
        md = e.mimeData()
        local = [Path(u.toLocalFile()) for u in md.urls() if u.isLocalFile()]
        if local:
            for p in local:
                if p.suffix.lower() == ".txt":
                    self.load_url_file(p)
        else:  # 브라우저 주소창에서 끌어온 링크
            text = "\n".join(u.toString() for u in md.urls()) if md.hasUrls() else md.text()
            current = self.url_edit.toPlainText().rstrip()
            self.url_edit.setPlainText((current + "\n" if current else "") + text.strip())
        e.acceptProposedAction()

    # ------------------------------------------------------------------ 종료/대화상자
    def closeEvent(self, e: QCloseEvent) -> None:
        if self.manager.busy:
            if not self._confirm("종료", "받는 중인 항목이 있습니다. 멈추고 종료할까요?\n"
                                        "다음에 실행하면 이어서 받을 수 있습니다."):
                e.ignore()
                return
        # 취소하기 전에 저장해야 받는 중이던 항목도 복원 목록에 들어간다
        self.save_queue()
        self.save_settings()
        self._closing = True
        self._save_timer.stop()
        if self.manager.busy:
            self.manager.cancel_all()
            self.manager.wait(15_000)
        e.accept()

    # ------------------------------------------------------------------ 설정
    def open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            self.apply_settings(dlg.result_settings())
            self.save_settings()

    def apply_settings(self, s: st.Settings) -> None:
        """설정 창 값(동시 개수·건너뛰기·파일 이름·쿠키)을 엔진에 반영한다. 받는 중인 항목은 그대로."""
        self.settings = s
        cookie_file = Path(s.cookies_file).expanduser() if s.cookies_mode == "file" and s.cookies_file else None
        common = dataclasses.replace(
            self.manager.base_common,
            archive_dir=self._archive_dir if s.skip_downloaded else None,
            filename_style=FilenameStyle(s.filename_style),
            cookies_from_browser=s.cookies_browser if s.cookies_mode == "browser" else None,
            cookie_file=cookie_file,
        )
        self.manager.base_common = common
        self.info.common = common
        self.manager.max_concurrent = s.max_concurrent
        langs = ", ".join(s.subtitle_lang_list) or "ko, en"
        self.subs_check.setText(f"자막 ({langs})")
        self.manager.kick()
        self._parse_timer.start()

    def _restore_ui(self, s: st.Settings) -> None:
        """메인 화면을 마지막으로 쓴 상태로."""
        (self.audio_mode_btn if s.mode == "audio" else self.video_mode_btn).setChecked(True)
        for combo, value in ((self.quality_combo, s.video_quality), (self.container_combo, s.video_container),
                             (self.audio_format_combo, s.audio_format), (self.bitrate_combo, s.audio_bitrate)):
            idx = combo.findData(value)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        self.subs_check.setChecked(s.video_subtitles)
        self.video_thumb_check.setChecked(s.video_thumbnail)
        self.art_check.setChecked(s.audio_thumbnail)
        if s.output_dir:
            self.output_edit.setText(s.output_dir)
        if s.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(s.window_geometry.encode("ascii")))

    def current_settings(self) -> st.Settings:
        """설정 + 메인 화면의 현재 상태."""
        return dataclasses.replace(
            self.settings,
            output_dir=self.output_edit.text().strip(),
            mode="video" if self.video_mode_btn.isChecked() else "audio",
            video_quality=self.quality_combo.currentData(),
            video_container=self.container_combo.currentData(),
            video_subtitles=self.subs_check.isChecked(),
            video_thumbnail=self.video_thumb_check.isChecked(),
            audio_format=self.audio_format_combo.currentData(),
            audio_bitrate=self.bitrate_combo.currentData(),
            audio_thumbnail=self.art_check.isChecked(),
            window_geometry=bytes(self.saveGeometry().toBase64()).decode("ascii"),
        )

    def save_settings(self) -> None:
        try:
            st.save(self.settings_file, self.current_settings())
        except OSError:
            pass

    # ------------------------------------------------------------------ 대기열 저장/복원
    def _schedule_save(self, *_):
        if self.queue_file is not None and not self._closing:
            self._save_timer.start()

    def save_queue(self) -> None:
        if self.queue_file is None or self._closing:
            return
        items = [StoredItem(url=it.url, key=it.key, kind=it.kind, spec=it.spec, output_dir=it.output_dir,
                            title=it.title, filename_prefix=it.filename_prefix)
                 for it in self.model.items if it.status in ACTIVE]
        try:
            queue_store.save(self.queue_file, items)
        except OSError:
            pass  # 저장 실패가 앱 사용을 막으면 안 된다

    def offer_restore(self) -> int:
        """지난번에 끝나지 않은 항목이 있으면 복원할지 묻는다. 복원한 개수를 돌려준다."""
        if self.queue_file is None:
            return 0
        stored = queue_store.load(self.queue_file)
        if not stored:
            return 0
        if not self._confirm("이어서 받기", f"지난번에 끝나지 않은 항목이 {len(stored)}개 있습니다.\n"
                                         "대기열에 다시 넣을까요?"):
            queue_store.save(self.queue_file, [])
            return 0
        new = [QueueItem(url=s.url, key=s.key, kind=s.kind, spec=s.spec, output_dir=s.output_dir,
                         title=s.title, filename_prefix=s.filename_prefix) for s in stored]
        self.model.add_items(new)
        for it in new:
            self._request_info(it)
        return len(new)

    def _ask_yes_no(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "유튜브 다운로더", text)

