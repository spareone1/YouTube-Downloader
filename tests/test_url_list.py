import pytest

from ytd.core.url_list import normalize, parse_text, read_text_file

ID = "jNQXAC9IVRw"
VIDEO = f"https://www.youtube.com/watch?v={ID}"


@pytest.mark.parametrize("raw", [
    f"https://youtu.be/{ID}",
    f"youtu.be/{ID}?si=abc",
    f"https://www.youtube.com/watch?v={ID}&t=30s",
    f"http://m.youtube.com/watch?feature=share&v={ID}",
    f"https://www.youtube.com/shorts/{ID}",
    f"https://www.youtube.com/live/{ID}?feature=share",
    f"https://www.youtube.com/embed/{ID}",
    f"https://music.youtube.com/watch?v={ID}",
    f"www.youtube.com/watch?v={ID}",
    f'"https://youtu.be/{ID}"',
    f"<https://youtu.be/{ID}>",
])
def test_video_forms_normalize_to_same_url(raw):
    assert normalize(raw) == (VIDEO, "video", f"v:{ID}")


def test_playlist():
    assert normalize("https://www.youtube.com/playlist?list=PL123abc") == (
        "https://www.youtube.com/playlist?list=PL123abc", "playlist", "p:PL123abc")


def test_video_with_list_prefers_video_by_default():
    url = f"https://www.youtube.com/watch?v={ID}&list=PL123abc&index=3"
    assert normalize(url)[1] == "video"
    assert normalize(url, prefer_video=False)[1] == "playlist"


def test_channel():
    assert normalize("https://www.youtube.com/@SomeChannel/videos") == (
        "https://www.youtube.com/@SomeChannel/videos", "channel", "c:@somechannel")


@pytest.mark.parametrize("raw", [
    "https://example.com/watch?v=jNQXAC9IVRw",
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/",
    "https://www.youtube.com/feed/subscriptions",
    "그냥 글자",
    "ftp://youtu.be/jNQXAC9IVRw",
])
def test_invalid(raw):
    assert normalize(raw) is None


def test_parse_text_dedupes_skips_comments_and_reports_bad_lines():
    text = "\n".join([
        "# 내 플레이리스트",
        f"https://youtu.be/{ID}",
        "",
        f"https://www.youtube.com/watch?v={ID}&t=5s",   # 중복
        "https://example.com/x",                        # 잘못된 줄
        f"https://youtu.be/aaaaaaaaaaa, https://youtu.be/bbbbbbbbbbb",  # 한 줄에 2개
        "   https://www.youtube.com/playlist?list=PLxyz   ",
    ])
    r = parse_text(text)
    assert [i.key for i in r.items] == [f"v:{ID}", "v:aaaaaaaaaaa", "v:bbbbbbbbbbb", "p:PLxyz"]
    assert [i.line_no for i in r.items] == [2, 6, 6, 7]
    assert r.duplicates == 1
    assert r.invalid == [(5, "https://example.com/x")]
    assert r.summary == "4개 인식됨 · 중복 1 · 잘못된 줄 1"


def test_parse_text_counts_existing_queue_as_duplicate():
    r = parse_text(f"https://youtu.be/{ID}", existing_keys={f"v:{ID}"})
    assert r.items == [] and r.duplicates == 1


def test_line_with_good_and_bad_token_keeps_good_and_reports_line():
    r = parse_text(f"https://youtu.be/{ID} 메모")
    assert len(r.items) == 1 and r.invalid == [(1, f"https://youtu.be/{ID} 메모")]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp949"])
def test_read_text_file_encodings(tmp_path, encoding):
    p = tmp_path / "urls.txt"
    p.write_bytes(f"# 한글 메모\r\nhttps://youtu.be/{ID}\r\n".encode(encoding))
    text = read_text_file(p)
    assert text.startswith("# 한글 메모")
    assert parse_text(text).items[0].key == f"v:{ID}"
