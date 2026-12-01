"""yt-dlp 오류 메시지 → 사용자가 이해할 수 있는 한국어 메시지."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class UserError:
    message: str  # 사용자에게 보여줄 문장
    detail: str   # 원본 오류 (자세히 보기용)

    def __str__(self) -> str:
        return self.message


# (정규식, 메시지) — 위에서부터 먼저 맞는 것을 쓴다.
_RULES: list[tuple[str, str]] = [
    (r"private video", "비공개 영상이라 받을 수 없습니다."),
    (r"members[- ]only|join this channel", "채널 멤버십 전용 영상입니다."),
    (r"confirm your age|age[- ]restricted|inappropriate for some users",
     "연령 제한 영상입니다. 설정에서 로그인 쿠키를 지정하세요."),
    (r"not a bot", "유튜브가 자동 접속으로 판단해 막았습니다. 잠시 후 다시 시도하거나 설정에서 로그인 쿠키를 지정하세요."),
    (r"sign in|login required|requires authentication", "로그인이 필요한 영상입니다. 설정에서 로그인 쿠키를 지정하세요."),
    (r"removed|terminated|video (is )?unavailable|does not exist|no longer available|has been deleted",
     "영상을 볼 수 없습니다 (삭제되었거나 비공개)."),
    (r"not available in your country|geo.?restrict", "이 지역에서는 볼 수 없는 영상입니다."),
    (r"premieres in|live event will begin|this live event", "아직 시작하지 않은 실시간/최초 공개 영상입니다."),
    (r"unsupported url|is not a valid url", "지원하지 않는 주소입니다. 유튜브 영상/재생목록 주소인지 확인하세요."),
    (r"ffmpeg.*not (found|installed)|ffprobe.*not found", "ffmpeg를 실행하지 못했습니다. 압축을 모두 푼 폴더에서 실행했는지, 백신이 ffmpeg.exe를 막지 않았는지 확인한 뒤 프로그램을 다시 켜 보세요."),
    (r"could not find \w+ cookies database",
     "그 브라우저의 쿠키를 찾지 못했습니다. 브라우저가 설치되어 있고 YouTube에 로그인했는지 확인하세요."),
    (r"operation not permitted.*(cookies|safari)",
     "macOS가 Safari 쿠키 접근을 막았습니다. 시스템 설정 > 개인정보 보호 및 보안 > 전체 디스크 접근 권한에서 "
     "이 앱을 허용하거나, 다른 브라우저를 사용하세요."),
    (r"could not copy.*cookie|failed to decrypt|cookies? database|keyring|secretstorage",
     "브라우저 쿠키를 읽지 못했습니다. 브라우저를 닫고 다시 시도하거나 Firefox 또는 cookies.txt를 사용하세요."),
    (r"requested format is not available", "요청한 형식을 찾을 수 없습니다. 다른 화질을 선택하세요."),
    (r"http error 403", "유튜브가 다운로드를 거부했습니다 (403). 프로그램 업데이트가 필요할 수 있습니다."),
    (r"http error 429|too many requests", "요청이 너무 많아 잠시 막혔습니다. 몇 분 뒤 다시 시도하세요."),
    (r"getaddrinfo|name or service not known|nodename nor servname|temporary failure in name resolution"
     r"|network is unreachable|timed out|connection (reset|refused|aborted)|unable to download webpage",
     "인터넷 연결을 확인하세요."),
    (r"no space left|disk full", "저장 공간이 부족합니다."),
    (r"permission denied|access is denied", "저장 폴더에 쓸 권한이 없습니다. 다른 폴더를 선택하세요."),
]
_COMPILED = [(re.compile(p, re.IGNORECASE), m) for p, m in _RULES]

_PREFIX = re.compile(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)?([\w-]{11}:\s*)?", re.IGNORECASE)


def to_user_error(exc_or_msg: BaseException | str) -> UserError:
    raw = str(exc_or_msg).strip()
    for rx, message in _COMPILED:
        if rx.search(raw):
            return UserError(message, raw)
    cleaned = _PREFIX.sub("", raw, count=1).strip() or "알 수 없는 오류"
    return UserError(f"다운로드에 실패했습니다: {cleaned}", raw)
