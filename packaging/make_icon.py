"""앱 아이콘(assets/icon.png, 1024px) 생성. 한 번 만들어 저장소에 넣어 둔다.

    QT_QPA_PLATFORM=offscreen python packaging/make_icon.py
PyInstaller가 Pillow로 .ico(Windows)/.icns(macOS)로 바꿔 쓴다.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

ROOT = Path(__file__).resolve().parents[1]
SIZE = 1024


def draw(size: int = SIZE) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 1024

    # macOS 아이콘 격자에 맞춘 여백 + 둥근 사각형
    margin = 100 * s
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0, QColor("#6d63ff"))
    grad.setColorAt(1, QColor("#3f35c9"))
    path = QPainterPath()
    path.addRoundedRect(rect, 185 * s, 185 * s)
    p.fillPath(path, grad)

    # 아래 화살표 + 받침선 (다운로드)
    white = QColor("#ffffff")
    pen = QPen(white, 76 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    cx = size / 2
    p.drawLine(QPointF(cx, 300 * s), QPointF(cx, 610 * s))
    arrow = QPainterPath(QPointF(cx - 150 * s, 470 * s))
    arrow.lineTo(QPointF(cx, 620 * s))
    arrow.lineTo(QPointF(cx + 150 * s, 470 * s))
    p.drawPath(arrow)
    p.drawLine(QPointF(cx - 210 * s, 735 * s), QPointF(cx + 210 * s, 735 * s))
    p.end()
    return img


def main() -> int:
    app = QGuiApplication(sys.argv)  # noqa: F841 (QPainter에 필요)
    out = ROOT / "assets"
    out.mkdir(exist_ok=True)
    draw().save(str(out / "icon.png"))
    draw(256).save(str(out / "icon-256.png"))  # Linux .desktop / AppImage용
    print("저장:", out / "icon.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
