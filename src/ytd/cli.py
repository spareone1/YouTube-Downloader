"""개발·디버깅용 간단 CLI. GUI와 같은 core를 사용한다.

    python -m ytd.cli video URL [URL...] [-q 720] [-c mp4] [-o DIR]
    python -m ytd.cli audio URL [URL...] [-f mp3] [-b 192]
    python -m ytd.cli info URL
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yt_dlp

from ytd import __version__
from ytd.core import engine, fmt, paths
from ytd.core.options import (
    AUDIO_BITRATES, AUDIO_FORMATS, VIDEO_CONTAINERS, VIDEO_QUALITIES,
    AudioSpec, CommonSpec, FilenameStyle, VideoSpec,
)

EXIT_OK, EXIT_PARTIAL, EXIT_ENV = 0, 1, 2


def _print_progress(p: engine.Progress) -> None:
    if p.status == "downloading":
        pct = f"{p.percent:5.1f}%" if p.percent is not None else "  ?  %"
        speed = f"{fmt.size(p.speed)}/s" if p.speed else ""
        line = f"  {pct}  {fmt.size(p.downloaded)}/{fmt.size(p.total)}  {speed}  남은 시간 {fmt.duration(p.eta)}"
    else:
        line = f"  {p.stage}"
    sys.stdout.write("\r" + line.ljust(70))
    sys.stdout.flush()


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ytd-cli", description="유튜브 영상/음원 다운로더 (개발용 CLI)")
    ap.add_argument("--version", action="version",
                    version=f"ytd {__version__} (yt-dlp {yt_dlp.version.__version__})")
    sub = ap.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("urls", nargs="+", metavar="URL")
    common.add_argument("-o", "--output", type=Path, help="저장 폴더 (기본: 다운로드/ytd)")
    common.add_argument("--force", action="store_true", help="이미 받은 영상도 다시 받기")
    common.add_argument("--with-id", action="store_true", help="파일명에 영상 ID 붙이기")
    common.add_argument("--cookies-from-browser", metavar="BROWSER", help="chrome, firefox, edge, safari ...")
    common.add_argument("--cookies", type=Path, metavar="FILE", help="cookies.txt 파일")

    v = sub.add_parser("video", parents=[common], help="영상 받기")
    v.add_argument("-q", "--quality", default="best",
                   choices=["best", *map(str, VIDEO_QUALITIES)], help="화질 (기본 best)")
    v.add_argument("-c", "--container", default="mp4", choices=VIDEO_CONTAINERS)
    v.add_argument("--subs", default="", help="자막 언어, 쉼표 구분 (예: ko,en)")
    v.add_argument("--auto-subs", action="store_true", help="자동 생성 자막 포함")
    v.add_argument("--embed-thumbnail", action="store_true")

    a = sub.add_parser("audio", parents=[common], help="음원 받기")
    a.add_argument("-f", "--format", default="mp3", choices=AUDIO_FORMATS)
    a.add_argument("-b", "--bitrate", type=int, default=192, choices=AUDIO_BITRATES)
    a.add_argument("--no-thumbnail", action="store_true", help="앨범 아트 넣지 않기")

    i = sub.add_parser("info", help="정보만 보기")
    i.add_argument("url", metavar="URL")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    if args.cmd == "info":
        common = CommonSpec(output_dir=paths.default_output_dir(), js_runtimes=paths.js_runtimes())
        try:
            info = engine.fetch_info(args.url, common)
        except engine.InfoError as e:
            print(f"오류: {e.error.message}", file=sys.stderr)
            return EXIT_PARTIAL
        kind = "재생목록" if info.is_playlist else "영상"
        print(f"[{kind}] {info.title}")
        print(f"  업로더: {info.uploader or '-'}   길이: {fmt.duration(info.duration)}   ID: {info.id}")
        for n, e in enumerate(info.entries, 1):
            print(f"  {n:3d}. {e.title}  ({fmt.duration(e.duration)})")
        return EXIT_OK

    ffmpeg = paths.find_ffmpeg()
    if ffmpeg is None:
        print("오류: ffmpeg를 찾을 수 없습니다. (macOS: brew install ffmpeg / Ubuntu: sudo apt install ffmpeg)",
              file=sys.stderr)
        return EXIT_ENV

    if args.cmd == "video":
        spec = VideoSpec(
            quality="best" if args.quality == "best" else int(args.quality),
            container=args.container,
            subtitles=tuple(s.strip() for s in args.subs.split(",") if s.strip()),
            auto_subtitles=args.auto_subs,
            embed_thumbnail=args.embed_thumbnail,
        )
    else:
        spec = AudioSpec(format=args.format, bitrate=args.bitrate, embed_thumbnail=not args.no_thumbnail)

    common = CommonSpec(
        output_dir=(args.output or paths.default_output_dir()).expanduser(),
        filename_style=FilenameStyle.TITLE_ID if args.with_id else FilenameStyle.TITLE,
        archive_dir=None if args.force else paths.archive_dir(),
        ffmpeg_location=ffmpeg,
        js_runtimes=paths.js_runtimes(),
        cookies_from_browser=args.cookies_from_browser,
        cookie_file=args.cookies,
    )

    ok = skipped = failed = 0
    for n, url in enumerate(args.urls, 1):
        print(f"[{n}/{len(args.urls)}] {url}  ({spec.label})")
        try:
            r = engine.download(url, spec, common, on_progress=_print_progress)
        except KeyboardInterrupt:
            print("\n취소했습니다.")
            return EXIT_PARTIAL
        sys.stdout.write("\r" + " " * 70 + "\r")
        if r.skipped:
            skipped += 1
            print("  건너뜀: 이미 받은 영상입니다 (--force 로 다시 받기)")
        elif r.ok:
            ok += 1
            print(f"  완료: {r.filepath}")
        else:
            failed += 1
            print(f"  실패: {r.error.message if r.error else '알 수 없는 오류'}")

    print(f"\n총 {len(args.urls)}개 · 완료 {ok} · 건너뜀 {skipped} · 실패 {failed}")
    return EXIT_PARTIAL if failed else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
