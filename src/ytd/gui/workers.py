"""작업 스레드에서 다운로드를 돌리고, 결과를 시그널로 GUI 스레드에 전달한다.

규칙: 작업 스레드는 모델을 직접 건드리지 않는다. 모든 화면 갱신은 시그널 → GUI 스레드에서.
"""
from __future__ import annotations

import dataclasses
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from ytd.core import engine
from ytd.core.errors import to_user_error
from ytd.core.options import FILENAME_TEMPLATES, CommonSpec

from .queue_model import QueueModel, Status

DownloadFn = Callable[..., engine.Result]
_PROGRESS_INTERVAL = 0.1  # 초. 진행 시그널을 너무 자주 보내지 않는다.


class _TaskSignals(QObject):
    progress = Signal(object, object)  # item_id, engine.Progress
    finished = Signal(object, object)  # item_id, engine.Result


class DownloadTask(QRunnable):
    def __init__(self, item_id: int, url: str, spec, common: CommonSpec, download_fn: DownloadFn):
        super().__init__()
        self.setAutoDelete(False)  # 매니저가 참조를 들고 있다가 끝나면 버린다
        self.item_id = item_id
        self.url = url
        self.spec = spec
        self.common = common
        self.download_fn = download_fn
        self.cancel = threading.Event()
        self.signals = _TaskSignals()

    def run(self) -> None:
        last = 0.0

        def on_progress(p: engine.Progress) -> None:
            nonlocal last
            now = time.monotonic()
            if p.status != "downloading" or now - last >= _PROGRESS_INTERVAL:
                last = now
                self.signals.progress.emit(self.item_id, p)

        try:
            result = self.download_fn(self.url, self.spec, self.common, on_progress, self.cancel)
        except Exception as e:  # download는 예외를 안 던지게 되어 있지만 마지막 안전망
            result = engine.Result(self.url, ok=False, error=to_user_error(e))
        self.signals.finished.emit(self.item_id, result)


class DownloadManager(QObject):
    """대기열에서 대기 항목을 꺼내 최대 max_concurrent개씩 받는다."""

    all_finished = Signal()
    item_finished = Signal(object)  # item_id

    def __init__(self, model: QueueModel, base_common: CommonSpec,
                 download_fn: DownloadFn = engine.download, max_concurrent: int = 2, parent=None):
        super().__init__(parent)
        self.model = model
        self.base_common = base_common
        self.download_fn = download_fn
        self.max_concurrent = max_concurrent
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.tasks: dict[int, DownloadTask] = {}
        self.running = False
        self.run_ids: list[int] = []  # 이번 실행(시작 → 모두 끝남)에서 받은 항목. 요약 창용

    @property
    def busy(self) -> bool:
        return bool(self.tasks)

    def start(self) -> None:
        if not self.running:
            self.run_ids = []
        self.running = True
        self._fill()

    def kick(self) -> None:
        """새 항목이 추가됐을 때: 실행 중이면 바로 이어서 받는다."""
        if self.running:
            self._fill()

    def _fill(self) -> None:
        while self.running and len(self.tasks) < self.max_concurrent:
            item = self.model.next_pending()
            if item is None:
                break
            common = dataclasses.replace(self.base_common, output_dir=item.output_dir)
            if item.filename_prefix:
                template = item.filename_prefix.replace("%", "%%") + \
                    FILENAME_TEMPLATES[self.base_common.filename_style]
                common = dataclasses.replace(common, extra={**common.extra, "outtmpl": {"default": template}})
            self.run_ids.append(item.id)
            task = DownloadTask(item.id, item.url, item.spec, common, self.download_fn)
            task.signals.progress.connect(self._on_progress)
            task.signals.finished.connect(self._on_finished)
            self.tasks[item.id] = task
            self.model.update_item(item.id, status=Status.RUNNING, stage="준비 중", percent=None, error=None)
            self.pool.start(task)
        if self.running and not self.tasks:
            self.running = False
            self.all_finished.emit()

    @Slot(object, object)
    def _on_progress(self, item_id: int, p: engine.Progress) -> None:
        task = self.tasks.get(item_id)
        if task is None or task.cancel.is_set():
            return
        self.model.update_item(item_id, percent=p.percent, speed=p.speed, eta=p.eta, stage=p.stage)

    @Slot(object, object)
    def _on_finished(self, item_id: int, r: engine.Result) -> None:
        self.tasks.pop(item_id, None)
        changes: dict = {"speed": None, "eta": None, "stage": ""}
        if r.cancelled:
            changes.update(status=Status.CANCELLED, percent=None)
        elif r.skipped:
            changes.update(status=Status.SKIPPED, percent=None)
        elif r.ok:
            changes.update(status=Status.DONE, percent=100.0, filepath=r.filepath)
        else:
            changes.update(status=Status.FAILED, percent=None, error=r.error)
        item = self.model.get(item_id)
        if r.title and item is not None and not item.title:
            changes["title"] = r.title
        self.model.update_item(item_id, **changes)
        self.item_finished.emit(item_id)
        self._fill()

    def cancel(self, ids: set[int]) -> None:
        for item_id in ids:
            task = self.tasks.get(item_id)
            if task is not None:
                task.cancel.set()
                self.model.update_item(item_id, stage="취소하는 중…")
            else:
                item = self.model.get(item_id)
                if item is not None and item.status == Status.PENDING:
                    self.model.update_item(item_id, status=Status.CANCELLED)

    def cancel_all(self) -> None:
        self.running = False
        self.cancel({it.id for it in self.model.items if it.status in (Status.PENDING, Status.RUNNING)})

    def wait(self, msecs: int = 10_000) -> bool:
        return self.pool.waitForDone(msecs)
