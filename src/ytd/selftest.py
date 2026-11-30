"""패키징된 앱이 제대로 동작하는지 확인: `ytd --selftest [--offline] [--out 결과.txt]`.

빌드 직후(로컬·CI)에 돌린다. Windows 창 모드 exe는 콘솔 출력이 없으므로 --out 파일로 결과를 남긴다.
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

TEST_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # 19초짜리 공개 영상


def _version_line(exe: Path, arg: str = "-version") -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    out = subprocess.run([str(exe), arg], capture_output=True, text=True, timeout=30, creationflags=flags)
    return (out.stdout or out.stderr).strip().splitlines()[0]


def run(offline: bool = False, out: Path | None = None) -> int:
    lines: list[str] = []
    failures: list[str] = []

    def log(msg: str) -> None:
        lines.append(msg)

    def check(name: str, fn) -> object:
        try:
            result = fn()
            log(f"[ OK ] {name}: {result}")
            return result
        except Exception as e:
            failures.append(name)
            log(f"[FAIL] {name}: {e}")
            log("       " + traceback.format_exc().strip().replace("\n", "\n       "))
            return None

    import yt_dlp

    from ytd import __version__
    from ytd.core import engine, paths
    from ytd.core.options import AudioSpec, CommonSpec

    log(f"ytd {__version__} · yt-dlp {yt_dlp.version.__version__} · Python {platform.python_version()} · "
        f"{platform.system()} {platform.machine()} · frozen={getattr(sys, 'frozen', False)}")

    def ffmpeg_check():
        d = paths.find_ffmpeg()
        if d is None:
            raise RuntimeError("ffmpeg를 찾지 못함")
        exe = ".exe" if os.name == "nt" else ""
        probe = d / f"ffprobe{exe}"
        if not probe.is_file():
            raise RuntimeError(f"ffprobe 없음: {probe}")
        return f"{d} · {_version_line(d / f'ffmpeg{exe}')}"

    check("ffmpeg", ffmpeg_check)

    def js_check():
        rt = paths.js_runtimes()
        path = rt.get("deno", {}).get("path")
        if path:
            return f"동봉된 deno {_version_line(Path(path), '--version')} ({path})"
        return f"동봉된 런타임 없음 → 시스템 {', '.join(rt)} 사용"

    check("JS 런타임", js_check)

    def gui_check():
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from ytd.gui import theme
        from ytd.gui.main_window import MainWindow
        app = QApplication.instance() or QApplication([])
        theme.install(app)
        w = MainWindow(paths.find_ffmpeg(), load_thumbnails=False)
        w.show()
        app.processEvents()
        img = w.grab()
        w.close()
        return f"메인 창 {img.width()}x{img.height()} (플랫폼 {app.platformName()})"

    check("GUI", gui_check)

    if not offline:
        common = CommonSpec(output_dir=Path(tempfile.mkdtemp(prefix="ytd-selftest-")),
                            ffmpeg_location=paths.find_ffmpeg(), js_runtimes=paths.js_runtimes())

        def info_check():
            info = engine.fetch_info(TEST_URL, common)
            return f"{info.title} ({info.duration}s)"

        def download_check():
            r = engine.download(TEST_URL, AudioSpec(), common)
            if not r.ok or r.filepath is None:
                raise RuntimeError(r.error.detail if r.error else "실패")
            return f"{r.filepath.name} {r.filepath.stat().st_size // 1024}KB"

        check("정보 조회(네트워크)", info_check)
        check("mp3 다운로드(네트워크)", download_check)

    log("결과: " + ("통과" if not failures else f"실패 {len(failures)}개 — {', '.join(failures)}"))
    text = "\n".join(lines) + "\n"
    if out is not None:
        Path(out).write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        try:
            sys.stdout.write(text)
            sys.stdout.flush()
        except (OSError, ValueError, UnicodeEncodeError):
            pass
    return 0 if not failures else 1


def main(argv: list[str]) -> int:
    out = None
    if "--out" in argv:
        i = argv.index("--out")
        if i + 1 < len(argv):
            out = Path(argv[i + 1])
    return run(offline="--offline" in argv, out=out)
