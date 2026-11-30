"""현재 OS용 배포 파일을 만든다.

    python packaging/build.py              # 도구 받기 → PyInstaller → 자체 점검(오프라인) → 압축
    python packaging/build.py --network    # 자체 점검에서 실제 다운로드까지 확인
    python packaging/build.py --no-deno    # deno 없이 (용량 ↓, 사용자 PC의 deno/node에 의존)

결과 (dist/) — 파일 이름에 버전을 넣지 않는다 (README 버튼이 최신 릴리스의 같은 이름 파일을 바로 받음):
  Windows  ytd-windows-x64.zip                 (ytd 폴더 안 ytd.exe)
  macOS    ytd-macos-<arm64|x64>.dmg            (YTDownloader.app)
  Linux    ytd-linux-x86_64.AppImage  +  ytd-linux-x86_64.tar.gz
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

# Windows 콘솔/CI의 기본 출력 인코딩(cp1252)은 한글을 못 써서 print에서 멈춘다 → UTF-8로
for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
DIST = ROOT / "dist"
WORK = ROOT / "build"
sys.path.insert(0, str(ROOT / "src"))
from ytd import __version__  # noqa: E402

APPIMAGETOOL = "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"


def plat_key() -> str:
    return "win" if sys.platform.startswith("win") else "mac" if sys.platform == "darwin" else "linux"


def run(cmd: list[str], **kw) -> None:
    print("$", " ".join(map(str, cmd)))
    env = dict(kw.pop("env", None) or os.environ, PYTHONUTF8="1")
    subprocess.run([str(c) for c in cmd], check=True, env=env, **kw)


def app_dir(key: str) -> Path:
    """빌드된 실행 파일이 있는 폴더."""
    if key == "mac":
        return DIST / "YTDownloader.app" / "Contents" / "MacOS"
    return DIST / "ytd"


def selftest(key: str, network: bool) -> None:
    exe = app_dir(key) / ("ytd.exe" if key == "win" else "ytd")
    report = WORK / "selftest.txt"
    report.unlink(missing_ok=True)
    cmd = [exe, "--selftest", "--out", report] + ([] if network else ["--offline"])
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    code = subprocess.run([str(c) for c in cmd], env=env, timeout=600).returncode
    print(report.read_text(encoding="utf-8") if report.exists() else "(점검 결과 파일이 없습니다)")
    if code != 0:
        raise SystemExit("자체 점검 실패")


def package(key: str) -> list[Path]:
    arch = platform.machine().lower()
    outs: list[Path] = []
    if key == "win":
        out = DIST / "ytd-windows-x64.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in (DIST / "ytd").rglob("*"):
                z.write(f, Path("ytd") / f.relative_to(DIST / "ytd"))
        outs.append(out)
    elif key == "mac":
        arch_name = "arm64" if arch in ("arm64", "aarch64") else "x64"
        out = DIST / f"ytd-macos-{arch_name}.dmg"
        out.unlink(missing_ok=True)
        stage = WORK / "dmg"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        shutil.copytree(DIST / "YTDownloader.app", stage / "YTDownloader.app", symlinks=True)
        shutil.copytree(WORK / "licenses", stage / "LICENSES")
        (stage / "Applications").symlink_to("/Applications")  # 끌어다 놓아 설치
        run(["hdiutil", "create", "-volname", "YTDownloader", "-srcfolder", stage, "-ov", "-format", "UDZO", out])
        outs.append(out)
    else:
        base = "ytd-linux-x86_64"
        tgz = DIST / f"{base}.tar.gz"
        with tarfile.open(tgz, "w:gz") as t:
            t.add(DIST / "ytd", arcname="ytd")
        outs.append(tgz)
        outs.append(build_appimage(base))
    return outs


def build_appimage(base: str) -> Path:
    appdir = WORK / "AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    (appdir / "usr").mkdir(parents=True)
    shutil.copytree(DIST / "ytd", appdir / "usr" / "bin", symlinks=True)
    shutil.copy(ROOT / "packaging" / "linux" / "ytd.desktop", appdir / "ytd.desktop")
    shutil.copy(ROOT / "assets" / "icon-256.png", appdir / "ytd.png")
    apprun = appdir / "AppRun"
    apprun.write_text('#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\nexec "$HERE/usr/bin/ytd" "$@"\n')
    apprun.chmod(0o755)

    tool = WORK / "tools" / "appimagetool-x86_64.AppImage"
    if not tool.exists():
        tool.parent.mkdir(parents=True, exist_ok=True)
        print("appimagetool 받는 중…")
        urllib.request.urlretrieve(APPIMAGETOOL, tool)
        tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    out = DIST / f"{base}.AppImage"
    # CI처럼 FUSE가 없는 환경에서도 돌도록 압축을 풀어서 실행
    run([tool, appdir, out], env=dict(os.environ, ARCH="x86_64", APPIMAGE_EXTRACT_AND_RUN="1"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-deno", action="store_true")
    ap.add_argument("--network", action="store_true", help="자체 점검에서 실제 다운로드까지")
    ap.add_argument("--skip-fetch", action="store_true", help="vendor/ 도구를 받지 않음 (이미 있을 때)")
    args = ap.parse_args()
    key = plat_key()

    if not args.skip_fetch:
        run([sys.executable, ROOT / "packaging" / "fetch_vendor.py"] + (["--no-deno"] if args.no_deno else []))
    if args.no_deno:
        shutil.rmtree(ROOT / "vendor" / "deno", ignore_errors=True)

    import notices  # packaging/notices.py
    licenses = notices.build(download_source=True)

    for p in (DIST / "ytd", DIST / "YTDownloader.app"):
        shutil.rmtree(p, ignore_errors=True)
    run([sys.executable, "-m", "PyInstaller", ROOT / "packaging" / "ytd.spec", "--noconfirm", "--clean",
         "--distpath", DIST, "--workpath", WORK / "pyinstaller"])
    selftest(key, args.network)
    if key != "mac":  # 압축을 풀었을 때 바로 보이게 (macOS는 dmg 안에 둔다)
        shutil.copytree(licenses, DIST / "ytd" / "LICENSES", dirs_exist_ok=True)
    outs = package(key)
    outs += sorted(DIST.glob("ffmpeg-*-source.*"))
    print("\n완료:")
    for o in outs:
        print(f"  {o.relative_to(ROOT)}  ({o.stat().st_size / 1e6:.0f}MB)")
    return 0


def _annotate_failure() -> None:
    """CI에서 실패 원인을 로그인 없이 볼 수 있는 주석으로 남긴다."""
    if os.environ.get("GITHUB_ACTIONS"):
        import traceback
        tail = " / ".join(traceback.format_exc().strip().splitlines()[-4:])[:900]
        print(f"::error title=build.py::{tail}", flush=True)


if __name__ == "__main__":
    try:
        code = main()
    except SystemExit as e:
        if e.code not in (0, None):  # 정상 종료(0)는 실패가 아니다
            _annotate_failure()
        raise
    except Exception:
        _annotate_failure()
        raise
    sys.exit(code)
