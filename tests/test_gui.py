import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from ytd.core import engine  # noqa: E402
from ytd.core.errors import UserError  # noqa: E402
from ytd.core.options import AudioSpec, VideoSpec  # noqa: E402
from ytd.gui.main_window import MainWindow  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from ytd.gui.queue_model import InfoState, QueueItem, Status  # noqa: E402

OK, FAIL, SKIP, SLOW = "aaaaaaaaaaa", "fffffffffff", "sssssssssss", "ccccccccccc"
SLOW2 = "cdddddddddd"   # c로 시작 → 느림
FAIL2 = "fgggggggggg"   # 정보는 되지만 다운로드에서 실패


class FakeDownloader:
    """URL의 영상 ID에 따라 성공/실패/건너뜀/느림(취소될 때까지)을 흉내 낸다."""

    def __init__(self):
        self.calls: list[tuple[str, object, Path]] = []
        self.max_parallel = 0
        self._running = 0
        self._lock = threading.Lock()

    def __call__(self, url, spec, common, on_progress=None, cancel=None):
        with self._lock:
            self.calls.append((url, spec, common.output_dir, common))
            self._running += 1
            self.max_parallel = max(self.max_parallel, self._running)
        try:
            vid = url.rsplit("=", 1)[-1]
            steps = 10_000 if vid.startswith("c") else 5
            for i in range(steps):
                if cancel is not None and cancel.is_set():
                    return engine.Result(url, ok=False, cancelled=True)
                on_progress(engine.Progress("downloading", percent=i * 100 / 5, speed=1e6, eta=5 - i,
                                            stage="다운로드 중"))
                time.sleep(0.01)
            if vid.startswith("f"):
                return engine.Result(url, ok=False, error=UserError("비공개 영상이라 받을 수 없습니다.", "Private video"))
            if vid == SKIP:
                return engine.Result(url, ok=True, skipped=True)
            return engine.Result(url, ok=True, filepath=common.output_dir / f"{vid}.mp4", title=f"제목 {vid}")
        finally:
            with self._lock:
                self._running -= 1


@pytest.fixture
def fake():
    return FakeDownloader()


class FakeFetcher:
    """정보 조회 흉내: FAIL 영상은 비공개 오류, 재생목록은 항목 3개."""

    def __init__(self):
        self.calls: list[str] = []
        self.gate = threading.Event()
        self.gate.set()

    def __call__(self, url, common):
        self.calls.append(url)
        self.gate.wait(5)
        vid = url.rsplit("=", 1)[-1]
        if vid == FAIL:
            raise engine.InfoError(UserError("비공개 영상이라 받을 수 없습니다.", "Private video"))
        if "list=" in url:
            entries = [engine.VideoInfo(id=f"e{i}", title=f"곡 {i + 1}", url=f"u{i}") for i in range(4)]
            entries[2] = engine.VideoInfo(id="e2", title="[Private video]", url="u2")
            return engine.VideoInfo(id=vid, title="내 재생목록", url=url, uploader="채널", is_playlist=True,
                                    entries=entries)
        return engine.VideoInfo(id=vid, title=f"제목 {vid}", url=url, uploader="채널", duration=225)


@pytest.fixture
def fetcher():
    return FakeFetcher()


@pytest.fixture
def window(qtbot, tmp_path, fake, fetcher):
    w = MainWindow(ffmpeg=Path("/fake/ffmpeg"), download_fn=fake, archive_dir=tmp_path / "archive",
                   confirm=lambda *a: True, fetch_fn=fetcher, load_thumbnails=False)
    w._warn = lambda text: setattr(w, "last_warning", text)
    w.output_edit.setText(str(tmp_path / "out"))
    qtbot.addWidget(w)
    return w


def urls(*ids):
    return "\n".join(f"https://youtu.be/{i}" for i in ids)


def statuses(w):
    return [it.status for it in w.model.items]


def test_add_from_input_dedupes_and_keeps_bad_lines(window):
    window.url_edit.setPlainText(urls(OK, OK) + "\n잘못된 줄\nhttps://www.youtube.com/playlist?list=PLabc")
    assert window.add_from_input() == 2
    assert [it.kind for it in window.model.items] == ["video", "playlist"]
    assert window.url_edit.toPlainText() == "잘못된 줄"
    # 같은 영상을 다시 넣으면 중복
    window.url_edit.setPlainText(f"https://www.youtube.com/watch?v={OK}&t=3")
    assert window.add_from_input() == 0
    assert len(window.model.items) == 2


def test_only_invalid_input_warns(window):
    window.url_edit.setPlainText("https://example.com")
    assert window.add_from_input() == 0
    assert "1번째 줄" in window.last_warning


def test_parse_label_updates(window, qtbot):
    window.url_edit.setPlainText(urls(OK, OK) + "\nxx")
    qtbot.waitUntil(lambda: window.parse_label.text() == "1개 인식됨 · 중복 1 · 잘못된 줄 1", timeout=2000)


def test_item_remembers_spec_and_output_dir_at_add_time(window, tmp_path):
    window.url_edit.setPlainText(urls(OK))
    window.add_from_input()
    window.audio_mode_btn.setChecked(True)
    window.audio_format_combo.setCurrentText("flac")
    window.output_edit.setText(str(tmp_path / "other"))
    window.url_edit.setPlainText(urls(FAIL))
    window.add_from_input()
    a, b = window.model.items
    assert isinstance(a.spec, VideoSpec) and a.output_dir == tmp_path / "out"
    assert isinstance(b.spec, AudioSpec) and b.spec.format == "flac" and b.output_dir == tmp_path / "other"


def test_audio_option_enabling(window):
    window.audio_mode_btn.setChecked(True)
    assert window.option_stack.currentWidget() is window.audio_row
    window.audio_format_combo.setCurrentText("flac")
    assert not window.bitrate_combo.isEnabled()
    window.audio_format_combo.setCurrentText("wav")
    assert not window.art_check.isEnabled()
    assert window.current_spec().embed_thumbnail is False
    window.audio_format_combo.setCurrentText("mp3")
    assert window.bitrate_combo.isEnabled() and window.art_check.isEnabled()


def test_sequential_download_with_mixed_results(window, fake, qtbot):
    window.url_edit.setPlainText(urls(OK, FAIL, SKIP))
    window.add_from_input()
    qtbot.waitUntil(lambda: not window.info.busy, timeout=3000)
    assert window.start_btn.isEnabled()
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        window.start_downloads()
    assert statuses(window) == [Status.DONE, Status.FAILED, Status.SKIPPED]
    # 정보 단계에서 실패한 영상은 받으러 가지 않는다
    assert sorted(c[0].rsplit("=", 1)[-1] for c in fake.calls) == sorted([OK, SKIP])
    done, failed, _ = window.model.items
    assert done.title == f"제목 {OK}" and done.filepath.name == f"{OK}.mp4"
    assert failed.error.message.startswith("비공개")
    assert "실패 1" in window.summary_label.text()
    assert not window.start_btn.isEnabled()


def test_items_added_while_running_are_picked_up(window, fake, qtbot):
    window.url_edit.setPlainText(urls(OK))
    window.add_from_input()
    window.start_downloads()
    window.url_edit.setPlainText(urls(SKIP))
    window.add_from_input()
    qtbot.waitUntil(lambda: not window.manager.running, timeout=5000)
    assert statuses(window) == [Status.DONE, Status.SKIPPED]


def test_cancel_running_and_pending(window, qtbot):
    window.url_edit.setPlainText(urls(SLOW, SLOW2, OK))
    window.add_from_input()
    window.start_downloads()
    qtbot.waitUntil(lambda: window.model.items[1].percent is not None, timeout=3000)
    window.table.selectAll()
    assert window.cancel_btn.isEnabled()
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        window.cancel_selected()
    assert statuses(window) == [Status.CANCELLED, Status.CANCELLED, Status.CANCELLED]


def test_failed_item_can_be_added_again_and_clear_finished(window, qtbot):
    window.url_edit.setPlainText(urls(FAIL, OK))
    window.add_from_input()
    qtbot.waitUntil(lambda: not window.info.busy, timeout=3000)
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        window.start_downloads()
    window.url_edit.setPlainText(urls(FAIL))
    assert window.add_from_input() == 1  # 실패한 것은 다시 넣을 수 있다
    window.clear_finished()
    assert statuses(window) == [Status.PENDING]


def test_close_while_busy_cancels(window, qtbot):
    window.url_edit.setPlainText(urls(SLOW))
    window.add_from_input()
    window.start_downloads()
    qtbot.waitUntil(lambda: window.manager.busy, timeout=2000)
    window.close()
    qtbot.waitUntil(lambda: not window.manager.busy, timeout=5000)
    assert statuses(window) == [Status.CANCELLED]


def test_no_ffmpeg_disables_start(qtbot, tmp_path, fake):
    w = MainWindow(ffmpeg=None, download_fn=fake, archive_dir=tmp_path / "archive",
                   fetch_fn=FakeFetcher(), load_thumbnails=False)
    qtbot.addWidget(w)
    w.url_edit.setPlainText(urls(OK))
    w.add_from_input()
    assert not w.start_btn.isEnabled()


def test_load_url_file_appends(window, tmp_path):
    f = tmp_path / "list.txt"
    f.write_bytes(f"# 메모\r\nhttps://youtu.be/{OK}\r\n".encode("cp949"))
    window.url_edit.setPlainText(urls(FAIL))
    window.load_url_file(f)
    assert window.add_from_input() == 2


def test_same_video_in_different_format_is_not_duplicate(window):
    window.url_edit.setPlainText(urls(OK))
    assert window.add_from_input() == 1
    window.audio_mode_btn.setChecked(True)
    window.url_edit.setPlainText(urls(OK))
    assert window.add_from_input() == 1      # mp3는 별개
    window.url_edit.setPlainText(urls(OK))
    assert window.add_from_input() == 0      # mp3 두 번은 중복
    window.video_mode_btn.setChecked(True)
    window.quality_combo.setCurrentText("720p")
    window.url_edit.setPlainText(urls(OK))
    assert window.add_from_input() == 1      # 다른 화질도 별개


# ---------------- M3: 정보 미리 가져오기 · 우클릭 메뉴 ----------------

def test_info_fills_title_uploader_duration(window, qtbot):
    window.url_edit.setPlainText(urls(OK))
    window.add_from_input()
    item = window.model.items[0]
    qtbot.waitUntil(lambda: item.info_state.value == "done", timeout=3000)
    assert item.title == f"제목 {OK}"
    assert item.secondary_text == "채널 · 03:45"


def test_info_loading_text_then_failure_marks_pending_failed(window, fetcher, qtbot):
    fetcher.gate.clear()
    window.url_edit.setPlainText(urls(FAIL))
    window.add_from_input()
    item = window.model.items[0]
    assert item.secondary_text == "정보 가져오는 중…"
    fetcher.gate.set()
    qtbot.waitUntil(lambda: item.status == Status.FAILED, timeout=3000)
    assert item.secondary_text.startswith("비공개")


def test_same_video_two_formats_fetches_info_once(window, fetcher, qtbot):
    window.url_edit.setPlainText(urls(OK))
    window.add_from_input()
    window.audio_mode_btn.setChecked(True)
    window.url_edit.setPlainText(urls(OK))
    window.add_from_input()
    qtbot.waitUntil(lambda: all(it.title for it in window.model.items), timeout=3000)
    assert len(fetcher.calls) == 1


def test_playlist_info_shows_entry_count(window, qtbot):
    window.url_edit.setPlainText("https://www.youtube.com/playlist?list=PLabc")
    window.add_from_input()
    item = window.model.items[0]
    qtbot.waitUntil(lambda: item.title == "내 재생목록", timeout=3000)
    assert item.secondary_text == "영상 4개 · 고르는 중 · 채널"
    window.playlist_dialog.reject()
    assert item.display_title == "[재생목록] 내 재생목록"


def test_retry_refetches_info_and_starts(window, fetcher, qtbot):
    window.url_edit.setPlainText(urls(FAIL))
    window.add_from_input()
    item = window.model.items[0]
    qtbot.waitUntil(lambda: item.status == Status.FAILED, timeout=3000)
    window.table.selectRow(0)
    names = [a[0] for a in window.context_actions(window.selected_items()) if a]
    assert "다시 시도" in names and "오류 자세히 보기" in names and "취소" not in names
    window.retry_selected()
    assert len(fetcher.calls) == 2   # 정보를 다시 가져온다
    qtbot.waitUntil(lambda: not window.manager.running and not window.info.busy, timeout=5000)
    assert item.status == Status.FAILED


def test_context_actions_for_done_item(window, qtbot):
    window.url_edit.setPlainText(urls(OK))
    window.add_from_input()
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        window.start_downloads()
    window.table.selectRow(0)
    names = [a[0] if a else "-" for a in window.context_actions(window.selected_items())]
    assert names[:2] == ["파일 열기", "파일 위치 열기"]
    assert "다시 시도" not in names and names[-1] == "목록에서 제거"


def test_remove_running_item_cancels_it(window, qtbot):
    window.url_edit.setPlainText(urls(SLOW, OK))
    window.add_from_input()
    window.start_downloads()
    qtbot.waitUntil(lambda: window.model.items[0].status == Status.RUNNING, timeout=3000)
    window.table.selectRow(0)
    window.remove_selected()
    assert [it.url[-11:] for it in window.model.items] == [OK]
    qtbot.waitUntil(lambda: not window.manager.running, timeout=5000)
    assert window.model.items[0].status == Status.DONE


def test_copy_urls(window):
    from PySide6.QtWidgets import QApplication
    window.url_edit.setPlainText(urls(OK, SKIP))
    window.add_from_input()
    window.table.selectAll()
    window.copy_urls()
    assert QApplication.clipboard().text() == (
        f"https://www.youtube.com/watch?v={OK}\nhttps://www.youtube.com/watch?v={SKIP}")


# ---------------- M4: 동시 다운로드 · 재생목록 선택 · 요약 · 대기열 복원 ----------------

PLAYLIST = "https://www.youtube.com/playlist?list=PLabc"


def test_two_downloads_run_in_parallel(window, fake, qtbot):
    window.url_edit.setPlainText(urls(SLOW, SLOW2, OK))
    window.add_from_input()
    window.start_downloads()
    qtbot.waitUntil(lambda: fake.max_parallel == 2, timeout=3000)   # 실제로 스레드 2개가 동시에 실행
    assert window.model.items[2].status == Status.PENDING
    window.manager.cancel_all()
    qtbot.waitUntil(lambda: not window.manager.busy, timeout=5000)
    assert fake.max_parallel == 2


def _open_playlist(window, qtbot):
    window.url_edit.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: window.playlist_dialog is not None, timeout=3000)
    return window.playlist_dialog


def test_playlist_item_itself_is_not_downloadable(window, fetcher, qtbot):
    fetcher.gate.clear()
    window.url_edit.setPlainText(PLAYLIST)
    window.add_from_input()
    assert not window.start_btn.isEnabled()
    fetcher.gate.set()


def test_playlist_dialog_expands_into_numbered_videos(window, fake, qtbot, tmp_path):
    dlg = _open_playlist(window, qtbot)
    assert [n for n, _ in dlg.selected()] == [1, 2, 4]           # 3번은 비공개 → 기본 해제
    assert "볼 수 없는 영상 1개" in dlg.findChildren(type(dlg.count_label))[1].text()
    dlg.list.item(1).setCheckState(Qt.CheckState.Unchecked)       # 2번 빼기
    assert dlg.ok_btn.text() == "2개 추가"
    dlg.accept()
    qtbot.waitUntil(lambda: window.playlist_dialog is None, timeout=2000)
    items = window.model.items
    assert [it.title for it in items] == ["곡 1", "곡 4"]
    assert all(it.kind == "video" and it.info_state.value == "done" for it in items)
    assert {it.output_dir for it in items} == {tmp_path / "out" / "내 재생목록"}
    assert [it.filename_prefix for it in items] == ["001 - ", "004 - "]
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        window.start_downloads()
    templates = sorted(c[3].extra["outtmpl"]["default"] for c in fake.calls)
    assert templates[0].startswith("001 - ") and templates[1].startswith("004 - ")


def test_playlist_dialog_without_folder(window, qtbot, tmp_path):
    dlg = _open_playlist(window, qtbot)
    dlg.folder_check.setChecked(False)
    dlg.accept()
    qtbot.waitUntil(lambda: window.playlist_dialog is None, timeout=2000)
    assert all(it.output_dir == tmp_path / "out" and it.filename_prefix == "" for it in window.model.items)


def test_playlist_dialog_search_and_select_none(window, qtbot):
    dlg = _open_playlist(window, qtbot)
    dlg.search.setText("곡 4")
    dlg._set_all(False)                       # 보이는 것(곡 4)만 해제
    assert [n for n, _ in dlg.selected()] == [1, 2]
    dlg.search.setText("")
    dlg._set_all(False)
    assert not dlg.ok_btn.isEnabled()
    dlg.reject()


def test_playlist_dialog_skip_removes_item(window, qtbot):
    dlg = _open_playlist(window, qtbot)
    dlg.reject()
    qtbot.waitUntil(lambda: not window.model.items, timeout=2000)


def test_playlist_skips_videos_already_queued(window, qtbot):
    window.url_edit.setPlainText("https://youtu.be/e0")  # 잘못된 ID라 무시됨 → 직접 넣기
    window.model.add_items([QueueItem(url="https://www.youtube.com/watch?v=e0", key="v:e0", spec=VideoSpec(),
                                      output_dir=window.output_dir(), info_state=InfoState.DONE)])
    dlg = _open_playlist(window, qtbot)
    dlg.accept()
    qtbot.waitUntil(lambda: window.playlist_dialog is None, timeout=2000)
    assert [it.key for it in window.model.items] == ["v:e0", "v:e1", "v:e3"]


def test_summary_dialog_after_run_with_failure_and_retry(window, fetcher, qtbot, tmp_path):
    window.url_edit.setPlainText(urls(OK, SKIP, FAIL2, FAIL))
    window.add_from_input()
    qtbot.waitUntil(lambda: not window.info.busy, timeout=3000)
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        window.start_downloads()
    dlg = window.summary_dialog
    assert dlg is not None and dlg.isVisible()
    # FAIL은 정보 단계에서 실패해 다운로드는 안 했지만 요약에는 들어가야 한다
    assert dlg.tile_values == {"완료": 1, "건너뜀": 1, "실패": 2, "취소": 0}
    assert dlg.failed_urls_text() == "\n".join(
        f"https://www.youtube.com/watch?v={v}" for v in (FAIL2, FAIL))
    out = tmp_path / "failed.txt"
    dlg.save_failed(out)
    from ytd.core.url_list import parse_text, read_text_file
    assert [i.key for i in parse_text(read_text_file(out)).items] == [f"v:{FAIL2}", f"v:{FAIL}"]
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        dlg._retry()
    qtbot.waitUntil(lambda: not window.info.busy, timeout=3000)
    assert statuses(window)[2:] == [Status.FAILED, Status.FAILED]  # 다시 실패 (가짜)
    # 두 번째 요약에는 다시 시도한 항목만
    assert window.summary_dialog.tile_values["완료"] == 0


def test_no_summary_for_single_success(window, qtbot):
    window.url_edit.setPlainText(urls(OK))
    window.add_from_input()
    with qtbot.waitSignal(window.manager.all_finished, timeout=5000):
        window.start_downloads()
    assert window.summary_dialog is None


def _make_window(qtbot, tmp_path, fake, queue_file, confirm=lambda *a: True):
    w = MainWindow(ffmpeg=Path("/fake/ffmpeg"), download_fn=fake, archive_dir=tmp_path / "archive",
                   confirm=confirm, fetch_fn=FakeFetcher(), load_thumbnails=False, queue_file=queue_file)
    qtbot.addWidget(w)
    return w


def test_queue_saved_and_restored(qtbot, tmp_path, fake):
    qf = tmp_path / "queue.json"
    w1 = _make_window(qtbot, tmp_path, fake, qf)
    w1.audio_mode_btn.setChecked(True)
    w1.url_edit.setPlainText(urls(OK, SKIP))
    w1.add_from_input()
    w1.close()
    assert qf.exists()
    w2 = _make_window(qtbot, tmp_path, fake, qf)
    assert w2.offer_restore() == 2
    assert [it.spec for it in w2.model.items] == [AudioSpec(), AudioSpec()]
    qtbot.waitUntil(lambda: all(it.title for it in w2.model.items), timeout=3000)


def test_restore_declined_deletes_file(qtbot, tmp_path, fake):
    qf = tmp_path / "queue.json"
    w1 = _make_window(qtbot, tmp_path, fake, qf)
    w1.url_edit.setPlainText(urls(OK))
    w1.add_from_input()
    w1.save_queue()
    w2 = _make_window(qtbot, tmp_path, fake, qf, confirm=lambda *a: False)
    assert w2.offer_restore() == 0 and not qf.exists()


def test_close_while_running_keeps_running_item_for_restore(qtbot, tmp_path, fake):
    qf = tmp_path / "queue.json"
    w = _make_window(qtbot, tmp_path, fake, qf)
    w.url_edit.setPlainText(urls(SLOW))
    w.add_from_input()
    w.start_downloads()
    qtbot.waitUntil(lambda: w.manager.busy, timeout=2000)
    w.close()
    from ytd.core import queue_store
    assert [s.key for s in queue_store.load(qf)] == [f"v:{SLOW}"]


def test_finished_queue_leaves_no_file(qtbot, tmp_path, fake):
    qf = tmp_path / "queue.json"
    w = _make_window(qtbot, tmp_path, fake, qf)
    w.url_edit.setPlainText(urls(OK))
    w.add_from_input()
    with qtbot.waitSignal(w.manager.all_finished, timeout=5000):
        w.start_downloads()
    w.save_queue()
    assert not qf.exists()


# ---------------- M5: 설정 ----------------

from ytd.core import settings as st  # noqa: E402
from ytd.core.settings import Settings  # noqa: E402
from ytd.gui.settings_dialog import SettingsDialog  # noqa: E402


def _settings_window(qtbot, tmp_path, fake, settings_file, fetch=None):
    w = MainWindow(ffmpeg=Path("/fake/ffmpeg"), download_fn=fake, archive_dir=tmp_path / "archive",
                   confirm=lambda *a: True, fetch_fn=fetch or FakeFetcher(), load_thumbnails=False,
                   settings_file=settings_file)
    qtbot.addWidget(w)
    return w


def test_main_screen_state_is_remembered(qtbot, tmp_path, fake):
    sf = tmp_path / "settings.json"
    w1 = _settings_window(qtbot, tmp_path, fake, sf)
    w1.audio_mode_btn.setChecked(True)
    w1.audio_format_combo.setCurrentText("flac")
    w1.quality_combo.setCurrentText("720p")
    w1.subs_check.setChecked(True)
    w1.art_check.setChecked(False)
    w1.output_edit.setText(str(tmp_path / "내 폴더"))
    w1.resize(781, 641)  # 오프스크린 화면(800x800) 안에 들어가는 크기
    w1.close()
    w2 = _settings_window(qtbot, tmp_path, fake, sf)
    assert w2.audio_mode_btn.isChecked()
    assert w2.audio_format_combo.currentText() == "flac" and w2.quality_combo.currentText() == "720p"
    assert w2.subs_check.isChecked() and not w2.art_check.isChecked()
    assert w2.output_dir() == tmp_path / "내 폴더"
    assert (w2.size().width(), w2.size().height()) == (781, 641)


def test_settings_applied_to_downloads(qtbot, tmp_path, fake):
    w = _settings_window(qtbot, tmp_path, fake, None)
    w.apply_settings(Settings(max_concurrent=1, skip_downloaded=False, filename_style="title_id",
                              cookies_mode="browser", cookies_browser="firefox",
                              subtitle_langs="ja", auto_subtitles=True))
    assert w.manager.max_concurrent == 1
    w.subs_check.setChecked(True)
    spec = w.current_spec()
    assert spec.subtitles == ("ja",) and spec.auto_subtitles is True
    assert w.subs_check.text() == "자막 (ja)"
    w.url_edit.setPlainText(urls(OK))
    w.add_from_input()
    with qtbot.waitSignal(w.manager.all_finished, timeout=5000):
        w.start_downloads()
    common = fake.calls[0][3]
    assert common.archive_dir is None                     # 건너뛰기 끔
    assert common.filename_style.value == "title_id"
    assert common.cookies_from_browser == "firefox" and common.cookie_file is None
    assert w.info.common.cookies_from_browser == "firefox"  # 정보 조회에도 쿠키


def test_cookie_file_mode(qtbot, tmp_path, fake):
    w = _settings_window(qtbot, tmp_path, fake, None)
    w.apply_settings(Settings(cookies_mode="file", cookies_file=str(tmp_path / "c.txt"), cookies_browser="chrome"))
    assert w.manager.base_common.cookie_file == tmp_path / "c.txt"
    assert w.manager.base_common.cookies_from_browser is None
    w.apply_settings(Settings(cookies_mode="none"))
    assert w.manager.base_common.cookie_file is None and w.manager.base_common.cookies_from_browser is None


def test_prefer_video_setting_changes_watch_list_urls(qtbot, tmp_path, fake):
    w = _settings_window(qtbot, tmp_path, fake, None)
    url = f"https://www.youtube.com/watch?v={OK}&list=PLabc"
    w.apply_settings(Settings(prefer_video_over_list=False))
    w.url_edit.setPlainText(url)
    w.add_from_input()
    assert w.model.items[0].kind == "playlist"
    qtbot.waitUntil(lambda: w.playlist_dialog is not None, timeout=3000)
    w.playlist_dialog.reject()


def test_playlist_folder_choice_is_remembered(window, qtbot):
    window.url_edit.setPlainText("https://www.youtube.com/playlist?list=PLabc")
    window.add_from_input()
    qtbot.waitUntil(lambda: window.playlist_dialog is not None, timeout=3000)
    window.playlist_dialog.folder_check.setChecked(False)
    window.playlist_dialog.accept()
    qtbot.waitUntil(lambda: window.playlist_dialog is None, timeout=2000)
    assert window.settings.playlist_folder is False
    window.url_edit.setPlainText("https://www.youtube.com/playlist?list=PLother")
    window.add_from_input()
    qtbot.waitUntil(lambda: window.playlist_dialog is not None, timeout=3000)
    assert not window.playlist_dialog.folder_check.isChecked()
    window.playlist_dialog.reject()


def test_settings_dialog_roundtrip(qtbot, tmp_path):
    s = Settings(max_concurrent=3, skip_downloaded=False, filename_style="title_id", subtitle_langs="ja,en",
                 cookies_mode="file", cookies_file="/x/cookies.txt", prefer_video_over_list=False,
                 output_dir="/keep/me")
    dlg = SettingsDialog(s, platform="darwin")
    qtbot.addWidget(dlg)
    assert dlg.result_settings() == s                 # 아무것도 안 바꾸면 그대로
    assert not dlg.browser_combo.isEnabled() and dlg.cookie_file_edit.isEnabled()
    dlg.cookie_browser.setChecked(True)
    dlg.browser_combo.setCurrentIndex(dlg.browser_combo.findData("safari"))
    dlg.subs_edit.setText(" ko , en ,ja ")
    dlg.concurrent_combo.setCurrentIndex(0)
    r = dlg.result_settings()
    assert (r.cookies_mode, r.cookies_browser, r.subtitle_langs, r.max_concurrent) == ("browser", "safari", "ko,en,ja", 1)
    assert r.output_dir == "/keep/me"                 # 메인 화면 값은 건드리지 않음
    dlg._reset()
    r = dlg.result_settings()
    assert (r.max_concurrent, r.cookies_mode, r.skip_downloaded) == (2, "none", True)


def test_settings_dialog_cookie_file_check(qtbot, tmp_path):
    f = tmp_path / "cookies.txt"
    f.write_text("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx\n")
    dlg = SettingsDialog(Settings(cookies_mode="file", cookies_file=str(f)))
    qtbot.addWidget(dlg)
    dlg.check_cookies()
    assert dlg.check_label.text().startswith("✓") and "1개" in dlg.check_label.text()
    dlg.cookie_file_edit.setText(str(tmp_path / "없음.txt"))
    dlg.check_cookies()
    assert dlg.check_label.text().startswith("✗")


def test_settings_dialog_hides_safari_on_windows(qtbot):
    dlg = SettingsDialog(Settings(cookies_browser="safari"), platform="win32")
    qtbot.addWidget(dlg)
    assert dlg.browser_combo.findData("safari") == -1
    assert dlg.result_settings().cookies_browser == "chrome"


def test_version_is_visible(window, qtbot):
    from ytd import __version__
    assert window.windowTitle() == f"유튜브 다운로더 {__version__}"
    dlg = SettingsDialog(Settings())
    qtbot.addWidget(dlg)
    assert dlg.version_label.text().startswith(f"버전 {__version__} · yt-dlp ")
    assert 'href="https://github.com/spareone1/YouTube-Downloader">spareone</a>' in dlg.version_label.text()
    assert dlg.version_label.openExternalLinks()


def test_single_instance_brings_window_forward(qtbot):
    import uuid
    from PySide6.QtWidgets import QWidget
    from ytd.gui.app import SingleInstance, notify_running_instance
    key = f"ytd-test-{uuid.uuid4().hex[:8]}"
    assert not notify_running_instance(key, 200)
    guard = SingleInstance(key)
    w = QWidget()
    qtbot.addWidget(w)
    guard.window = w
    assert notify_running_instance(key, 1000)
    qtbot.waitUntil(w.isVisible, timeout=2000)
    guard.server.close()
