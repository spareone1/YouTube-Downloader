"""재생목록 선택 창 · 완료 요약 창."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from ytd.core import fmt
from ytd.core.engine import VideoInfo

from .queue_model import QueueItem, Status

# 재생목록 flat 조회에서 볼 수 없는 영상은 이런 제목으로 온다
_UNAVAILABLE_TITLES = {"[private video]", "[deleted video]", "[unavailable video]"}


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


def is_unavailable(entry: VideoInfo) -> bool:
    return (entry.title or "").strip().lower() in _UNAVAILABLE_TITLES


class PlaylistDialog(QDialog):
    """재생목록 항목을 체크박스로 보여주고 받을 것만 고른다."""

    def __init__(self, title: str, entries: list[VideoInfo], parent: QWidget | None = None):
        super().__init__(parent)
        self.entries = entries
        self.setWindowTitle("재생목록에서 고르기")
        self.resize(600, 620)

        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        head = _label(title, "section")
        head.setWordWrap(True)
        v.addWidget(head)
        unavailable = sum(is_unavailable(e) for e in entries)
        sub = f"영상 {len(entries)}개" + (f" · 볼 수 없는 영상 {unavailable}개는 제외했습니다" if unavailable else "")
        v.addWidget(_label(sub, "muted"))

        self.search = QLineEdit()
        self.search.setPlaceholderText("제목으로 찾기")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        v.addWidget(self.search)

        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        width = len(str(len(entries)))
        for n, e in enumerate(entries, 1):
            dur = f"   {fmt.duration(e.duration)}" if e.duration else ""
            it = QListWidgetItem(f"{n:0{width}d}.  {e.title}{dur}")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked if is_unavailable(e) else Qt.CheckState.Checked)
            it.setData(Qt.ItemDataRole.UserRole, n)
            self.list.addItem(it)
        self.list.itemChanged.connect(self._update_count)
        v.addWidget(self.list, stretch=1)

        row = QHBoxLayout()
        all_btn = _button("전체 선택", "ghost")
        none_btn = _button("전체 해제", "ghost")
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn.clicked.connect(lambda: self._set_all(False))
        row.addWidget(all_btn)
        row.addWidget(none_btn)
        row.addStretch(1)
        self.count_label = _label("", "muted")
        row.addWidget(self.count_label)
        v.addLayout(row)

        self.folder_check = QCheckBox("재생목록 이름으로 폴더를 만들고 파일 이름 앞에 번호 붙이기")
        self.folder_check.setChecked(True)
        v.addWidget(self.folder_check)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = _button("건너뛰기")
        cancel.setToolTip("이 재생목록은 받지 않고 대기열에서 뺍니다")
        cancel.clicked.connect(self.reject)
        self.ok_btn = _button("", "primary")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(self.ok_btn)
        v.addLayout(btns)
        self._update_count()

    def _set_all(self, checked: bool) -> None:
        """보이는(검색에 걸린) 항목만 바꾼다."""
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            it = self.list.item(i)
            if not it.isHidden():
                it.setCheckState(state)
        self.list.blockSignals(False)
        self._update_count()

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(bool(needle) and needle not in it.text().lower())

    def _update_count(self, *_) -> None:
        n = len(self.selected())
        self.count_label.setText(f"{n}개 선택 / 전체 {len(self.entries)}개")
        self.ok_btn.setText(f"{n}개 추가")
        self.ok_btn.setEnabled(n > 0)

    def selected(self) -> list[tuple[int, VideoInfo]]:
        """(재생목록 안 번호, 항목) 목록."""
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                n = it.data(Qt.ItemDataRole.UserRole)
                out.append((n, self.entries[n - 1]))
        return out

    @property
    def make_folder(self) -> bool:
        return self.folder_check.isChecked()


class SummaryDialog(QDialog):
    """다운로드가 모두 끝났을 때 결과 요약."""

    retry_requested = Signal(list)  # 실패한 item id 목록
    open_folder_requested = Signal()

    def __init__(self, items: list[QueueItem], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("다운로드 결과")
        self.resize(520, 380)
        self.failed = [it for it in items if it.status == Status.FAILED]
        counts = {s: sum(it.status == s for it in items) for s in Status}

        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(12)
        title = QLabel("모두 받았습니다" if not self.failed else "일부 항목을 받지 못했습니다")
        title.setObjectName("title")
        v.addWidget(title)
        v.addWidget(_label(f"총 {len(items)}개를 처리했습니다.", "muted"))

        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.tile_values: dict[str, int] = {}
        for name, status in (("완료", Status.DONE), ("건너뜀", Status.SKIPPED),
                             ("실패", Status.FAILED), ("취소", Status.CANCELLED)):
            self.tile_values[name] = counts[status]
            tile = QFrame()
            tile.setObjectName("card")
            tv = QVBoxLayout(tile)
            tv.setContentsMargins(14, 10, 14, 10)
            num = QLabel(str(counts[status]))
            num.setObjectName("title")
            tv.addWidget(num)
            tv.addWidget(_label(name, "muted"))
            tiles.addWidget(tile)
        v.addLayout(tiles)
        if counts[Status.SKIPPED]:
            v.addWidget(_label("건너뜀: 이미 같은 형식으로 받은 영상입니다.", "muted"))

        if self.failed:
            v.addWidget(_label("받지 못한 항목", "section"))
            lst = QListWidget()
            for it in self.failed:
                reason = it.error.message if it.error else "알 수 없는 오류"
                li = QListWidgetItem(f"{it.title or it.url}\n    {reason}")
                li.setToolTip(it.url)
                lst.addItem(li)
            v.addWidget(lst, stretch=1)
        else:
            v.addStretch(1)

        row = QHBoxLayout()
        if self.failed:
            copy_btn = _button("실패 목록 복사", "ghost")
            copy_btn.clicked.connect(self.copy_failed)
            save_btn = _button("실패 목록 저장…", "ghost")
            save_btn.clicked.connect(self._save_failed)
            row.addWidget(copy_btn)
            row.addWidget(save_btn)
        row.addStretch(1)
        folder_btn = _button("폴더 열기")
        folder_btn.clicked.connect(self.open_folder_requested.emit)
        row.addWidget(folder_btn)
        if self.failed:
            retry_btn = _button(f"실패한 {len(self.failed)}개 다시 시도", "primary")
            retry_btn.clicked.connect(self._retry)
            row.addWidget(retry_btn)
        close_btn = _button("닫기", None if self.failed else "primary")
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        v.addLayout(row)

    def failed_urls_text(self) -> str:
        return "\n".join(it.url for it in self.failed)

    def copy_failed(self) -> None:
        QApplication.clipboard().setText(self.failed_urls_text())

    def save_failed(self, path: Path) -> None:
        # 다시 불러올 수 있게 URL만 한 줄에 하나, 실패 이유는 # 메모로
        lines = []
        for it in self.failed:
            lines.append(f"# {it.title or ''} — {it.error.message if it.error else ''}".rstrip(" —"))
            lines.append(it.url)
        Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _save_failed(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "실패 목록 저장", str(Path.home() / "실패한_영상.txt"),
                                              "텍스트 파일 (*.txt)")
        if path:
            self.save_failed(Path(path))

    def _retry(self) -> None:
        self.retry_requested.emit([it.id for it in self.failed])
        self.accept()
