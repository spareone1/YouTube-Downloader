import pytest

from ytd.core.errors import to_user_error


@pytest.mark.parametrize("raw, expected_part", [
    ("ERROR: [youtube] abcdefghijk: Private video. Sign in if you've been granted access", "비공개"),
    ("ERROR: [youtube] abcdefghijk: Video unavailable. This video has been removed by the uploader", "삭제"),
    ("ERROR: [youtube] xxxxxxxxxxx: This video is unavailable", "삭제"),
    ("ERROR: [youtube] abcdefghijk: Sign in to confirm your age.", "연령 제한"),
    ("ERROR: [youtube] abcdefghijk: Sign in to confirm you’re not a bot.", "자동 접속"),
    ("ERROR: Unsupported URL: https://example.com/", "지원하지 않는 주소"),
    ("ERROR: [youtube] x: Unable to download webpage: <urlopen error [Errno 8] nodename nor servname provided>",
     "인터넷 연결"),
    ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "403"),
    ("ERROR: Postprocessing: ffprobe and ffmpeg not found.", "ffmpeg"),
    ("ERROR: Join this channel to get access to members-only content", "멤버십"),
    ("ERROR: Requested format is not available", "형식"),
    ("could not find firefox cookies database in '/Users/x/Library/Application Support/Firefox/Profiles'",
     "쿠키를 찾지 못했습니다"),
    ("Operation not permitted: '/Users/x/Library/Containers/com.apple.Safari/Data/Library/Cookies/Cookies.binarycookies'",
     "전체 디스크 접근 권한"),
    ("ERROR: Could not copy Chrome cookie database. See  https://github.com/yt-dlp/yt-dlp/issues/7271",
     "브라우저를 닫고"),
])
def test_known_errors(raw, expected_part):
    err = to_user_error(raw)
    assert expected_part in err.message
    assert err.detail == raw


def test_unknown_error_strips_prefix():
    err = to_user_error("ERROR: [youtube] abcdefghijk: something odd happened")
    assert err.message == "다운로드에 실패했습니다: something odd happened"


def test_accepts_exception():
    assert "비공개" in to_user_error(RuntimeError("Private video")).message
