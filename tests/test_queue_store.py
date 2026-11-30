from pathlib import Path

import pytest

from ytd.core import queue_store
from ytd.core.options import AudioSpec, VideoSpec
from ytd.core.queue_store import StoredItem


@pytest.mark.parametrize("spec", [
    VideoSpec(),
    VideoSpec(quality=720, container="mkv", subtitles=("ko", "en"), auto_subtitles=True, embed_thumbnail=True),
    AudioSpec(),
    AudioSpec(format="flac", bitrate=320, embed_thumbnail=False),
])
def test_spec_roundtrip(spec):
    assert queue_store.spec_from_dict(queue_store.spec_to_dict(spec)) == spec


def test_save_load_roundtrip(tmp_path):
    f = tmp_path / "cfg" / "queue.json"
    items = [
        StoredItem("https://www.youtube.com/watch?v=aaaaaaaaaaa", "v:aaaaaaaaaaa", "video", AudioSpec(),
                   tmp_path / "한글 폴더", title="노래 제목", filename_prefix="003 - "),
        StoredItem("https://www.youtube.com/playlist?list=PLx", "p:PLx", "playlist", VideoSpec(quality=1080),
                   tmp_path),
    ]
    queue_store.save(f, items)
    assert queue_store.load(f) == items
    assert not f.with_suffix(".tmp").exists()


def test_save_empty_removes_file(tmp_path):
    f = tmp_path / "queue.json"
    f.write_text("{}")
    queue_store.save(f, [])
    assert not f.exists()


@pytest.mark.parametrize("content", [None, "", "not json", '{"items": [{"url": 1}]}', "[]"])
def test_load_tolerates_missing_or_broken(tmp_path, content):
    f = tmp_path / "queue.json"
    if content is not None:
        f.write_text(content)
    assert queue_store.load(f) == []
