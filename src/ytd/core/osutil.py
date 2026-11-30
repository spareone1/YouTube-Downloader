"""OS별 동작: 파일 위치 열기(파일 선택된 상태로). Qt에 의존하지 않는다."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .paths import platform_key


def reveal_commands(path: Path, platform: str | None = None) -> list[list[str] | str]:
    """파일을 선택한 채로 파일 관리자를 여는 명령 후보 (앞에서부터 시도). 테스트를 위해 순수 함수로 분리."""
    key = platform_key(platform)
    if key == "win":
        # explorer는 /select, 와 경로를 한 인자로 받아야 해서 문자열 명령으로 넘긴다
        return [f'explorer /select,"{path}"']
    if key == "mac":
        return [["open", "-R", str(path)]]
    uri = path.resolve().as_uri()
    return [
        ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1", "--type=method_call",
         "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
         f"array:string:{uri}", "string:"],
        ["xdg-open", str(path.parent)],
    ]


def reveal_file(path: Path) -> bool:
    """파일 위치 열기. 성공하면 True. 파일이 없으면 폴더만 연다."""
    path = Path(path)
    if not path.exists():
        path = path.parent
        cmds = [["explorer", str(path)]] if platform_key() == "win" else \
            [["open", str(path)]] if platform_key() == "mac" else [["xdg-open", str(path)]]
    else:
        cmds = reveal_commands(path)
    for cmd in cmds:
        try:
            if isinstance(cmd, str):  # Windows
                subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return True
            if shutil.which(cmd[0]) is None:
                continue
            if cmd[0] == "dbus-send":
                # 파일 관리자가 이 인터페이스를 지원하지 않으면 실패 → 다음 후보(폴더 열기)
                if subprocess.run(cmd, capture_output=True, timeout=3).returncode != 0:
                    continue
                return True
            subprocess.Popen(cmd)
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False

