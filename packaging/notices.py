"""오픈소스 고지 만들기: build/licenses/ 에 라이선스 원문과 고지문을 모으고, FFmpeg 소스를 받는다.

build.py가 PyInstaller 전에 부른다. 결과는 앱 안(licenses/)과 배포 파일 옆(LICENSES/)에 들어간다.
FFmpeg는 GPL/LGPL이라 배포할 때 소스를 함께 제공해야 하므로, 동봉한 빌드와 같은 버전의 소스를
dist/ 에 받아 두고 CI가 릴리스에 함께 첨부한다.
"""
from __future__ import annotations

import importlib.metadata as md
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

# Windows 콘솔/CI의 기본 출력 인코딩(cp1252)은 한글을 못 써서 print에서 멈춘다 → UTF-8로
for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "licenses"
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT / "src"))
from ytd import AUTHOR, COPYRIGHT_YEAR, __version__  # noqa: E402
from ytd.core.paths import platform_key  # noqa: E402

REPO = "https://github.com/spareone1/YouTube-Downloader"
# 개발·빌드 도구는 배포물에 들어가지 않으므로 뺀다
_SKIP = {"pip", "setuptools", "wheel", "pytest", "pytest-qt", "pluggy", "iniconfig", "packaging", "pygments",
         "pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "macholib", "pefile", "pywin32-ctypes",
         "pillow", "ytd",
         # Qt 애드온은 빌드에서 뺀다 (packaging/ytd.spec의 excludes)
         "pyside6_addons", "pyside6_pdf", "pyside6_webengine"}
_LICENSE_FILE = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$", re.IGNORECASE)


def _exe(name: str) -> Path:
    return ROOT / "vendor" / name / platform_key() / (f"{name}.exe" if platform_key() == "win" else name)


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout


def ffmpeg_build() -> dict:
    """동봉한 ffmpeg의 버전·설정·라이선스·소스 위치."""
    exe = _exe("ffmpeg")
    if not exe.is_file():
        raise SystemExit(f"{exe} 가 없습니다. 먼저 packaging/fetch_vendor.py 를 실행하세요.")
    version_out = _run([str(exe), "-version"])
    first = version_out.splitlines()[0]
    config = next((l for l in version_out.splitlines() if l.startswith("configuration:")), "")
    gpl = "--enable-gpl" in config
    v3 = "--enable-version3" in config
    license_name = ("GPL" if gpl else "LGPL") + ("-3.0-or-later" if v3 else ("-2.0-or-later" if gpl else "-2.1-or-later"))
    version = first.split()[2]  # 예: "9.1-https://www.martin-riedl.de" 또는 "n9.1-3-gabc1234-20261130"
    commit = re.search(r"-g([0-9a-f]{7,40})", version)
    if commit:
        source_url = f"https://github.com/FFmpeg/FFmpeg/archive/{commit[1]}.tar.gz"
        source_name = f"ffmpeg-{commit[1]}-source.tar.gz"
    else:
        release = re.match(r"n?(\d+(?:\.\d+)*)", version)
        if not release:
            raise SystemExit(f"FFmpeg 버전을 알 수 없습니다: {first}")
        source_url = f"https://ffmpeg.org/releases/ffmpeg-{release[1]}.tar.xz"
        source_name = f"ffmpeg-{release[1]}-source.tar.xz"
    builder = ("https://git.martin-riedl.de/ffmpeg/build-script" if platform_key() == "mac"
               else "https://github.com/BtbN/FFmpeg-Builds")
    return {"first": first, "config": config, "license": license_name, "license_text": _run([str(exe), "-L"]),
            "source_url": source_url, "source_name": source_name, "builder": builder}


def python_packages() -> list[tuple[str, str, str, list]]:
    """(이름, 버전, 라이선스 표기, 라이선스 파일들) — 배포물에 들어가는 파이썬 패키지."""
    out = []
    for dist in md.distributions():
        name = dist.metadata["Name"] or ""
        if not name or name.lower() in _SKIP:
            continue
        lic = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        if len(lic) > 80 or not lic.strip():  # 본문 전체가 들어 있는 경우 등
            classifiers = [c.split("::")[-1].strip() for c in dist.metadata.get_all("Classifier") or []
                           if c.startswith("License ::")]
            lic = ", ".join(classifiers) or "파일 참조"
        files = [f for f in (dist.files or []) if _LICENSE_FILE.search(str(f))]
        out.append((name, dist.version, lic.strip(), [(f, dist.locate_file(f)) for f in files]))
    return sorted(out, key=lambda x: x[0].lower())


def build(download_source: bool = True) -> Path:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    ff = ffmpeg_build()

    for f in (ROOT / "licenses").glob("*.txt"):
        shutil.copy(f, OUT / f.name)
    (OUT / "FFmpeg-LICENSE.txt").write_text(ff["license_text"], encoding="utf-8")
    deno = _exe("deno")
    deno_line = None
    if deno.is_file():
        deno_line = _run([str(deno), "--version"]).splitlines()[0]
        lic = ROOT / "vendor" / "deno" / "LICENSE.md"
        if lic.is_file():
            shutil.copy(lic, OUT / "Deno-LICENSE.md")

    pkgs = python_packages()
    pkg_dir = OUT / "python-packages"
    for name, _ver, _lic, files in pkgs:
        for rel, src in files:
            src = Path(src)
            if src.is_file():
                dest = pkg_dir / name / Path(str(rel)).name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, dest)

    lines = [
        f"유튜브 다운로더 {__version__} — 오픈소스 고지 (Third-party notices)",
        f"소스 코드: {REPO}",
        f"Copyright (C) {COPYRIGHT_YEAR} {AUTHOR}",
        "이 프로그램의 라이선스: GPL-3.0-or-later (GPL-3.0.txt)",
        "",
        "이 프로그램은 아래 오픈소스 소프트웨어를 포함합니다. 각 라이선스 원문은 이 폴더에 있습니다.",
        "",
        "=" * 72,
        "FFmpeg",
        "=" * 72,
        f"버전: {ff['first']}",
        f"라이선스: {ff['license']} (FFmpeg-LICENSE.txt, "
        f"{'GPL-3.0.txt' if ff['license'].startswith('GPL') else 'LGPL-3.0.txt, GPL-3.0.txt'})",
        f"빌드 설정: {ff['config']}",
        f"빌드 스크립트: {ff['builder']}",
        "",
        "FFmpeg은 이 프로그램과 별도의 실행 파일(ffmpeg, ffprobe)로 들어 있으며, 프로그램은 이를 실행만 합니다.",
        "[소스 코드 제공]",
        f"  · 이 배포판의 FFmpeg 소스: 릴리스 페이지({REPO}/releases)에 함께 올린 {ff['source_name']}",
        f"  · 원본 위치: {ff['source_url']}",
        f"  · 함께 정적 링크된 라이브러리와 빌드 방법은 위 빌드 스크립트 저장소에 있습니다.",
        f"  · 위 파일을 구할 수 없으면 {REPO}/issues 로 요청해 주세요. 이 버전을 배포한 날부터",
        "    3년 동안 대응하는 소스 코드 전체를 제공합니다.",
        "",
    ]
    if deno_line:
        lines += ["=" * 72, "Deno", "=" * 72, f"버전: {deno_line}", "라이선스: MIT (Deno-LICENSE.md)",
                  "소스: https://github.com/denoland/deno", ""]
    lines += ["=" * 72, f"Python {platform.python_version()}", "=" * 72,
              "라이선스: PSF License (https://docs.python.org/3/license.html)", "",
              "=" * 72, "Python 패키지 (license 파일은 python-packages/ 폴더)", "=" * 72]
    lines += [f"  {name} {ver} — {lic}" for name, ver, lic, _ in pkgs]
    lines += ["", "Qt / Qt for Python(PySide6)은 LGPL-3.0으로 사용합니다 (LGPL-3.0.txt). 프로그램 폴더의 Qt 라이브러리를",
              "같은 버전의 다른 빌드로 바꿔 쓸 수 있습니다. 소스: https://download.qt.io/official_releases/QtForPython/", ""]
    (OUT / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"고지 작성: {OUT.relative_to(ROOT)} (파이썬 패키지 {len(pkgs)}개)")

    if download_source:
        DIST.mkdir(exist_ok=True)
        dest = DIST / ff["source_name"]
        if not dest.exists():
            print(f"FFmpeg 소스 받는 중: {ff['source_url']}")
            req = urllib.request.Request(ff["source_url"], headers={"User-Agent": "ytd-build-script"})
            with urllib.request.urlopen(req, timeout=300) as r:
                dest.write_bytes(r.read())
        print(f"FFmpeg 소스: {dest.relative_to(ROOT)} ({dest.stat().st_size / 1e6:.1f}MB)")
    return OUT


if __name__ == "__main__":
    build(download_source="--no-source" not in sys.argv)
