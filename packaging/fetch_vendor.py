"""동봉할 도구(ffmpeg·ffprobe·deno)를 현재 OS용으로 받아 vendor/ 아래에 둔다.

    python packaging/fetch_vendor.py            # ffmpeg + deno
    python packaging/fetch_vendor.py --no-deno  # ffmpeg만
    python packaging/fetch_vendor.py --force    # 있어도 다시 받기

받는 곳
- Windows/Linux ffmpeg: FFmpeg-Builds (BtbN) 정적 빌드, LGPL 판 (영상 인코딩을 하지 않으므로 충분, mp3는 포함)
- macOS ffmpeg: martin-riedl.de 정적 빌드 (Apple Silicon / Intel)
- deno: denoland/deno GitHub 릴리스 (유튜브 서명 계산용 JS 런타임)

받은 압축 파일은 build/vendor-cache/에 두고, 필요한 실행 파일만 꺼낸다 (압축 안의 경로는 쓰지 않음).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import platform
import re
import stat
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
CACHE = ROOT / "build" / "vendor-cache"
FFMPEG_BUILDS_API = "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/tags/latest"
UA = {"User-Agent": "ytd-build-script"}


def plat_key() -> str:
    if sys.platform.startswith("win"):
        return "win"
    if sys.platform == "darwin":
        return "mac"
    return "linux"


def mac_arch() -> str:
    return "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"


def _request(url: str) -> urllib.request.Request:
    headers = dict(UA)
    token = os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"  # CI에서 API 호출 제한 피하기
    return urllib.request.Request(url, headers=headers)


def download(url: str, name: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / name
    if cached.exists() and cached.stat().st_size > 0:
        print(f"  캐시 사용: {cached.name}")
        return cached.read_bytes()
    print(f"  받는 중: {url}")
    with urllib.request.urlopen(_request(url), timeout=300) as r:
        data = r.read()
    cached.write_bytes(data)
    print(f"  {len(data) / 1e6:.1f}MB")
    return data


def extract_member(data: bytes, archive_name: str, wanted: str) -> bytes:
    """압축 안에서 파일 이름(basename)이 wanted인 것을 꺼낸다."""
    if archive_name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for info in z.infolist():
                if not info.is_dir() and Path(info.filename).name == wanted:
                    return z.read(info)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as t:
            for m in t.getmembers():
                if m.isfile() and Path(m.name).name == wanted:
                    f = t.extractfile(m)
                    assert f is not None
                    return f.read()
    raise SystemExit(f"{archive_name} 안에서 {wanted}를 찾지 못했습니다.")


def install(content: bytes, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)
    dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"  → {dest.relative_to(ROOT)} ({len(content) / 1e6:.1f}MB)")


def ffmpeg_builds_asset(os_name: str) -> tuple[str, str]:
    """FFmpeg-Builds 'latest' 릴리스에서 가장 높은 안정 버전의 LGPL 정적 빌드를 고른다."""
    with urllib.request.urlopen(_request(FFMPEG_BUILDS_API), timeout=60) as r:
        assets = json.load(r).get("assets", [])
    ext = r"zip" if os_name == "win64" else r"tar\.xz"
    pattern = re.compile(rf"^ffmpeg-n(\d+)\.(\d+)-latest-{os_name}-lgpl-\1\.\2\.{ext}$")
    best = None
    for a in assets:
        m = pattern.match(a["name"])
        if m and (best is None or (int(m[1]), int(m[2])) > best[0]):
            best = ((int(m[1]), int(m[2])), a["name"], a["browser_download_url"])
    if best is None:  # 이름 규칙이 바뀌었으면 master 빌드로
        name = f"ffmpeg-master-latest-{os_name}-lgpl.{'zip' if os_name == 'win64' else 'tar.xz'}"
        return name, f"https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/{name}"
    return best[1], best[2]


def fetch_ffmpeg(key: str, force: bool) -> None:
    out = ROOT / "vendor" / "ffmpeg" / key
    exe = ".exe" if key == "win" else ""
    targets = [out / f"ffmpeg{exe}", out / f"ffprobe{exe}"]
    if not force and all(t.exists() for t in targets):
        print(f"ffmpeg: 이미 있음 ({out.relative_to(ROOT)})")
        return
    print("ffmpeg:")
    if key == "mac":
        arch = mac_arch()
        for tool in ("ffmpeg", "ffprobe"):
            url = f"https://ffmpeg.martin-riedl.de/redirect/latest/macos/{arch}/release/{tool}.zip"
            name = f"{tool}-macos-{arch}.zip"
            install(extract_member(download(url, name), name, tool), out / tool)
    else:
        name, url = ffmpeg_builds_asset("win64" if key == "win" else "linux64")
        data = download(url, name)
        for t in targets:
            install(extract_member(data, name, t.name), t)


DENO_TARGETS = {
    ("mac", "arm64"): "aarch64-apple-darwin",
    ("mac", "amd64"): "x86_64-apple-darwin",
    ("win", None): "x86_64-pc-windows-msvc",
    ("linux", None): "x86_64-unknown-linux-gnu",
}


def fetch_deno(key: str, force: bool) -> None:
    exe = "deno.exe" if key == "win" else "deno"
    dest = ROOT / "vendor" / "deno" / key / exe
    if dest.exists() and not force:
        print(f"deno: 이미 있음 ({dest.relative_to(ROOT)})")
        return
    print("deno:")
    target = DENO_TARGETS[(key, mac_arch() if key == "mac" else None)]
    name = f"deno-{target}.zip"
    data = download(f"https://github.com/denoland/deno/releases/latest/download/{name}", name)
    install(extract_member(data, name, exe), dest)
    lic = ROOT / "vendor" / "deno" / "LICENSE.md"
    lic.write_bytes(download("https://raw.githubusercontent.com/denoland/deno/main/LICENSE.md", "deno-LICENSE.md"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-deno", action="store_true", help="deno를 동봉하지 않음 (앱이 시스템 deno/node를 찾음)")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    key = plat_key()
    print(f"대상: {key}" + (f" ({mac_arch()})" if key == "mac" else ""))
    fetch_ffmpeg(key, args.force)
    if not args.no_deno:
        fetch_deno(key, args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
