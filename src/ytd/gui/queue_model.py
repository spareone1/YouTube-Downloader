"""다운로드 대기열: 항목 데이터 + Qt 표 모델."""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor

from ytd.core import fmt
from ytd.core.errors import UserError
from ytd.core.options import AudioSpec, Spec, VideoSpec, spec_slug

from . import theme


class InfoState(Enum):
    LOADING = "loading"
    DONE = "done"
    ERROR = "error"


class Status(Enum):
    PENDING = "대기"
    RUNNING = "받는 중"
    DONE = "완료"
    SKIPPED = "건너뜀"
    FAILED = "실패"
    CANCELLED = "취소됨"


FINISHED = {Status.DONE, Status.SKIPPED, Status.FAILED, Status.CANCELLED}
_ids = itertools.count(1)


@dataclass
class QueueItem:
    url: str
    key: str
    spec: Spec
    output_dir: Path
    kind: str = "video"  # "video" | "playlist" | "channel"
    title: str | None = None
    status: Status = Status.PENDING
    percent: float | None = None
    speed: float | None = None
    eta: int | None = None
    stage: str = ""
    filepath: Path | None = None
    error: UserError | None = None
    # 미리 가져온 정보 (추가 직후 백그라운드로 채움)
    info_state: InfoState = InfoState.LOADING
    uploader: str | None = None
    duration: float | None = None
    thumbnail_url: str | None = None
    entries: list = field(default_factory=list)  # 재생목록 항목 (engine.VideoInfo)
    filename_prefix: str = ""  # 재생목록에서 고른 영상: "003 - " 처럼 번호
    id: int = field(default_factory=lambda: next(_ids))

    @property
    def video_id(self) -> str | None:
        return self.key[2:] if self.key.startswith("v:") else None

    @property
    def secondary_text(self) -> str:
        """제목 아래 작은 글씨."""
        if self.status == Status.FAILED and self.error is not None:
            return self.error.message
        if self.status == Status.DONE and self.filepath is not None:
            return self.filepath.name
        if self.info_state == InfoState.LOADING:
            return "정보 가져오는 중…"
        parts = []
        if self.kind in ("playlist", "channel") and self.info_state == InfoState.DONE:
            parts.append(f"영상 {len(self.entries)}개 · 고르는 중")
        if self.uploader:
            parts.append(self.uploader)
        if self.duration:
            parts.append(fmt.duration(self.duration))
        return " · ".join(parts) or self.url

    @property
    def format_label(self) -> str:
        if isinstance(self.spec, VideoSpec):
            return f"{self.spec.container} {self.spec.label}"
        assert isinstance(self.spec, AudioSpec)
        return self.spec.label

    @property
    def display_title(self) -> str:
        prefix = {"playlist": "[재생목록] ", "channel": "[채널] "}.get(self.kind, "")
        return prefix + (self.title or self.url)


COL_TITLE, COL_FORMAT, COL_PROGRESS, COL_STATUS = range(4)
HEADERS = ("제목", "형식", "진행", "상태")
PercentRole = Qt.ItemDataRole.UserRole + 1
StatusRole = Qt.ItemDataRole.UserRole + 2
SecondaryRole = Qt.ItemDataRole.UserRole + 3  # 제목 아래 작은 글씨
ThumbRole = Qt.ItemDataRole.UserRole + 4      # QPixmap | None
LoadingRole = Qt.ItemDataRole.UserRole + 5    # 정보 가져오는 중인지


class QueueModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[QueueItem] = []
        self.thumbs: dict[int, object] = {}  # item_id → QPixmap

    # ---- Qt 모델 인터페이스 ----
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item = self.items[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if col == COL_TITLE:
                return item.display_title
            if col == COL_FORMAT:
                return item.format_label
            if col == COL_PROGRESS:
                return self._progress_text(item)
            if col == COL_STATUS:
                if item.status == Status.RUNNING and item.stage:
                    return item.stage
                return item.status.value
        if role == PercentRole and col == COL_PROGRESS:
            return item.percent
        if role == StatusRole:
            return item.status
        if role == SecondaryRole and col == COL_TITLE:
            return item.secondary_text
        if role == ThumbRole and col == COL_TITLE:
            return self.thumbs.get(item.id)
        if role == LoadingRole:
            return item.info_state == InfoState.LOADING
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == COL_TITLE:
                return f"{item.title}\n{item.url}" if item.title else item.url
            if col == COL_FORMAT and item.filepath is not None:
                return str(item.filepath)
            if col == COL_STATUS and item.error is not None:
                return f"{item.error.message}\n\n자세히: {item.error.detail}"
            if col == COL_STATUS and item.status == Status.SKIPPED:
                return "이미 같은 형식으로 받은 영상입니다."
            if col == COL_STATUS and item.filepath is not None:
                return str(item.filepath)
        if role == Qt.ItemDataRole.ForegroundRole and col == COL_FORMAT:
            return QColor(theme.current().muted)
        return None

    @staticmethod
    def _progress_text(item: QueueItem) -> str:
        if item.status == Status.DONE:
            return "100%"
        if item.status != Status.RUNNING or item.percent is None:
            return ""
        parts = [f"{item.percent:.0f}%"]
        if item.speed:
            parts.append(f"{fmt.size(item.speed)}/s")
        if item.eta is not None:
            parts.append(f"남은 {fmt.duration(item.eta)}")
        return " · ".join(parts)

    # ---- 조작 ----
    def add_items(self, new: list[QueueItem]) -> None:
        if not new:
            return
        start = len(self.items)
        self.beginInsertRows(QModelIndex(), start, start + len(new) - 1)
        self.items.extend(new)
        self.endInsertRows()

    def set_thumb(self, item_id: int, pixmap) -> None:
        self.thumbs[item_id] = pixmap
        row = self.row_of(item_id)
        if row >= 0:
            self.dataChanged.emit(self.index(row, COL_TITLE), self.index(row, COL_TITLE))

    def remove_ids(self, ids: set[int]) -> None:
        for i in ids:
            self.thumbs.pop(i, None)
        for row in reversed(range(len(self.items))):
            if self.items[row].id in ids:
                self.beginRemoveRows(QModelIndex(), row, row)
                del self.items[row]
                self.endRemoveRows()

    def row_of(self, item_id: int) -> int:
        for row, it in enumerate(self.items):
            if it.id == item_id:
                return row
        return -1

    def get(self, item_id: int) -> QueueItem | None:
        row = self.row_of(item_id)
        return self.items[row] if row >= 0 else None

    def update_item(self, item_id: int, **changes) -> None:
        row = self.row_of(item_id)
        if row < 0:
            return
        item = self.items[row]
        for k, v in changes.items():
            setattr(item, k, v)
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(HEADERS) - 1))

    def next_pending(self) -> QueueItem | None:
        """다음에 받을 영상. 재생목록/채널 항목 자체는 받지 않는다 (선택 창에서 영상들로 풀어진다)."""
        return next((it for it in self.items if it.status == Status.PENDING and it.kind == "video"), None)

    def keys(self, slug: str) -> set[str]:
        """중복 판단용: 같은 형식(slug)으로 이미 들어 있는 URL 키.
        다른 형식(예: 같은 영상의 mp4와 mp3)은 중복이 아니다. 실패/취소된 항목은 다시 넣을 수 있게 제외한다."""
        return {it.key for it in self.items
                if spec_slug(it.spec) == slug and it.status not in (Status.FAILED, Status.CANCELLED)}

    def counts(self) -> dict[Status, int]:
        out = {s: 0 for s in Status}
        for it in self.items:
            out[it.status] += 1
        return out

