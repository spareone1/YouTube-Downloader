"""추가 직후 백그라운드로 정보(제목·길이·채널)와 썸네일을 가져온다."""
from __future__ import annotations

import queue
import threading
from typing import Callable

from PySide6.QtCore import QObject, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ytd.core import engine
from ytd.core.errors import to_user_error
from ytd.core.options import CommonSpec

FetchFn = Callable[[str, CommonSpec], engine.VideoInfo]
MAX_PARALLEL_INFO = 4
THUMB_SIZE = (160, 90)  # 표에는 80x45로 그린다 (HiDPI 대비 2배)


def youtube_thumbnail_url(video_id: str) -> str:
    """정보를 기다리지 않고 바로 쓸 수 있는 썸네일 주소 (320x180)."""
    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"


class InfoFetcher(QObject):
    """URL 키별로 정보를 한 번만 가져온다 (같은 영상을 mp4·mp3로 넣어도 요청은 1번).

    데몬 스레드를 쓴다: 앱을 닫을 때 진행 중인 정보 조회(최대 수십 초)를 기다리지 않기 위해서.
    """

    done = Signal(object, object)    # key, VideoInfo
    failed = Signal(object, object)  # key, UserError
    _finished = Signal(object, object, bool)  # key, info|error, ok — 작업 스레드 → GUI 스레드

    def __init__(self, common: CommonSpec, fetch_fn: FetchFn = engine.fetch_info, parent=None):
        super().__init__(parent)
        self.common = common
        self.fetch_fn = fetch_fn
        self.cache: dict[str, engine.VideoInfo] = {}
        self._in_flight: set[str] = set()
        self._queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._finished.connect(self._on_finished)

    def fetch(self, key: str, url: str, force: bool = False) -> None:
        if not force and key in self.cache:
            self.done.emit(key, self.cache[key])
            return
        if key in self._in_flight:
            return  # 이미 가져오는 중
        self._in_flight.add(key)
        self._queue.put((key, url))
        if len(self._threads) < MAX_PARALLEL_INFO:
            t = threading.Thread(target=self._worker, name="ytd-info", daemon=True)
            self._threads.append(t)
            t.start()

    @property
    def busy(self) -> bool:
        return bool(self._in_flight)

    def _worker(self) -> None:
        while True:
            key, url = self._queue.get()
            try:
                result, ok = self.fetch_fn(url, self.common), True
            except engine.InfoError as e:
                result, ok = e.error, False
            except Exception as e:  # 마지막 안전망
                result, ok = to_user_error(e), False
            try:
                self._finished.emit(key, result, ok)
            except RuntimeError:
                return  # 창이 닫혀 이 객체가 이미 없어졌다 → 스레드 종료

    @Slot(object, object, bool)
    def _on_finished(self, key: str, payload, ok: bool) -> None:
        self._in_flight.discard(key)
        if ok:
            self.cache[key] = payload
            self.done.emit(key, payload)
        else:
            self.failed.emit(key, payload)


class ThumbnailLoader(QObject):
    """썸네일 이미지를 비동기로 받는다 (GUI 스레드, 블로킹 없음). 실패하면 조용히 무시."""

    loaded = Signal(object, object)  # url, QPixmap

    def __init__(self, parent=None):
        super().__init__(parent)
        self.net = QNetworkAccessManager(self)
        self.cache: dict[str, QPixmap] = {}
        self._pending: dict[str, QNetworkReply] = {}

    def request(self, url: str) -> None:
        if url in self.cache:
            self.loaded.emit(url, self.cache[url])
            return
        if url in self._pending:
            return
        req = QNetworkRequest(QUrl(url))
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        req.setTransferTimeout(15_000)
        reply = self.net.get(req)
        self._pending[url] = reply
        reply.finished.connect(lambda u=url, r=reply: self._on_finished(u, r))

    def _on_finished(self, url: str, reply: QNetworkReply) -> None:
        self._pending.pop(url, None)
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                return
            img = QImage()
            if not img.loadFromData(bytes(reply.readAll())):
                return
            pix = QPixmap.fromImage(img.scaled(
                *THUMB_SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation))
            self.cache[url] = pix
            self.loaded.emit(url, pix)
        finally:
            reply.deleteLater()
