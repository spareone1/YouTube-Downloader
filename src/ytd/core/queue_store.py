"""끝나지 않은 대기열을 파일로 저장/복원 (앱을 껐다 켜도 이어서 받기)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .options import AudioSpec, Spec, VideoSpec

VERSION = 1


@dataclass(frozen=True)
class StoredItem:
    url: str
    key: str
    kind: str
    spec: Spec
    output_dir: Path
    title: str | None = None
    filename_prefix: str = ""


def spec_to_dict(spec: Spec) -> dict:
    if isinstance(spec, VideoSpec):
        return {"type": "video", "quality": spec.quality, "container": spec.container,
                "subtitles": list(spec.subtitles), "auto_subtitles": spec.auto_subtitles,
                "embed_thumbnail": spec.embed_thumbnail}
    return {"type": "audio", "format": spec.format, "bitrate": spec.bitrate,
            "embed_thumbnail": spec.embed_thumbnail}


def spec_from_dict(d: dict) -> Spec:
    if d.get("type") == "video":
        return VideoSpec(quality=d.get("quality", "best"), container=d.get("container", "mp4"),
                         subtitles=tuple(d.get("subtitles", ())), auto_subtitles=d.get("auto_subtitles", False),
                         embed_thumbnail=d.get("embed_thumbnail", False))
    return AudioSpec(format=d.get("format", "mp3"), bitrate=d.get("bitrate", 192),
                     embed_thumbnail=d.get("embed_thumbnail", True))


def save(path: Path, items: list[StoredItem]) -> None:
    """비어 있으면 파일을 지운다. 쓰는 도중 꺼져도 깨지지 않게 임시 파일 → 교체."""
    path = Path(path)
    if not items:
        path.unlink(missing_ok=True)
        return
    data = {"version": VERSION, "items": [
        {"url": it.url, "key": it.key, "kind": it.kind, "spec": spec_to_dict(it.spec),
         "output_dir": str(it.output_dir), "title": it.title, "filename_prefix": it.filename_prefix}
        for it in items]}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def load(path: Path) -> list[StoredItem]:
    """파일이 없거나 깨졌으면 빈 목록 (복원 실패가 앱 실행을 막으면 안 된다)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return [StoredItem(url=d["url"], key=d["key"], kind=d.get("kind", "video"),
                           spec=spec_from_dict(d["spec"]), output_dir=Path(d["output_dir"]),
                           title=d.get("title"), filename_prefix=d.get("filename_prefix", ""))
                for d in data.get("items", [])]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
