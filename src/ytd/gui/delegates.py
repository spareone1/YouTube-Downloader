"""대기열 칸을 직접 그리는 delegate: 제목(2줄) · 진행 막대 · 상태 칩 · 비었을 때 안내."""
from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTableView

from . import theme
from .queue_model import LoadingRole, PercentRole, SecondaryRole, Status, StatusRole, ThumbRole

PAD = 12
THUMB_W, THUMB_H = 80, 45


def _draw_background(painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
    """선택/hover 배경과 줄 구분선만 그린다 (텍스트는 각 delegate가 직접)."""
    opt = QStyleOptionViewItem(option)
    opt.text = ""
    opt.icon = opt.icon.__class__()
    style = opt.widget.style() if opt.widget else None
    if style is not None:
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)


def _small(font: QFont, delta: int = -1, bold: bool = False) -> QFont:
    f = QFont(font)
    size = f.pixelSize() if f.pixelSize() > 0 else None
    if size:
        f.setPixelSize(size + delta)
    else:
        f.setPointSizeF(max(7.0, f.pointSizeF() + delta))
    f.setBold(bold)
    return f


def _draw_thumb(painter: QPainter, rect: QRectF, pixmap, loading: bool) -> None:
    t = theme.current()
    path = QPainterPath()
    path.addRoundedRect(rect, 6, 6)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setClipPath(path)
    if pixmap is not None and not pixmap.isNull():
        # 가운데를 기준으로 잘라서 채운다
        src = pixmap.rect()
        ratio = rect.width() / rect.height()
        if src.width() / src.height() > ratio:
            w = int(src.height() * ratio)
            src = QRect(src.left() + (src.width() - w) // 2, src.top(), w, src.height())
        else:
            h = int(src.width() / ratio)
            src = QRect(src.left(), src.top() + (src.height() - h) // 2, src.width(), h)
        painter.drawPixmap(rect, pixmap, QRectF(src))
    else:
        painter.fillRect(rect, QColor(t.track))
        if not loading:  # 재생 삼각형 자리표시
            c = rect.center()
            tri = QPolygonF([QPointF(c.x() - 5, c.y() - 7), QPointF(c.x() - 5, c.y() + 7), QPointF(c.x() + 7, c.y())])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(t.muted))
            painter.drawPolygon(tri)
    painter.restore()


class TitleDelegate(QStyledItemDelegate):
    """썸네일 + 제목 + 아래에 작은 회색 글씨(채널·길이 / 파일 이름 / 실패 이유)."""

    def paint(self, painter: QPainter, option, index):
        _draw_background(painter, option, index)
        t = theme.current()
        title = index.data(Qt.ItemDataRole.DisplayRole) or ""
        secondary = index.data(SecondaryRole) or ""
        failed = index.data(StatusRole) == Status.FAILED
        loading = bool(index.data(LoadingRole))
        r = option.rect.adjusted(PAD, 0, -PAD, 0)
        thumb_rect = QRectF(r.left(), r.top() + (r.height() - THUMB_H) / 2, THUMB_W, THUMB_H)
        _draw_thumb(painter, thumb_rect, index.data(ThumbRole), loading)
        r = r.adjusted(THUMB_W + 12, 0, 0, 0)

        painter.save()
        f1 = QFont(option.font)
        f2 = _small(option.font, -1)
        painter.setFont(f1)
        fm1 = painter.fontMetrics()
        if secondary:
            fm2_h = int(fm1.height() * 0.9)
            top = r.top() + (r.height() - fm1.height() - fm2_h - 2) // 2
            title_rect = QRect(r.left(), top, r.width(), fm1.height())
            sub_rect = QRect(r.left(), top + fm1.height() + 2, r.width(), fm2_h)
        else:
            title_rect, sub_rect = r, None
        painter.setPen(QColor(t.text))
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         fm1.elidedText(title, Qt.TextElideMode.ElideRight, title_rect.width()))
        if sub_rect is not None:
            painter.setFont(f2)
            painter.setPen(QColor(t.danger if failed else t.muted))
            if loading:
                f2.setItalic(True)
                painter.setFont(f2)
            mode = Qt.TextElideMode.ElideRight if failed else Qt.TextElideMode.ElideMiddle
            painter.drawText(sub_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             painter.fontMetrics().elidedText(secondary, mode, sub_rect.width()))
        painter.restore()


class TextDelegate(QStyledItemDelegate):
    """한 줄짜리 회색 글씨 (선택돼도 굵어지지 않게 직접 그린다)."""

    def paint(self, painter: QPainter, option, index):
        _draw_background(painter, option, index)
        painter.save()
        painter.setPen(QColor(theme.current().muted))
        r = option.rect.adjusted(PAD, 0, -PAD, 0)
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.drawText(r, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, r.width()))
        painter.restore()


class ProgressDelegate(QStyledItemDelegate):
    """얇은 둥근 진행 막대 + 아래 작은 글씨(퍼센트 · 속도 · 남은 시간)."""

    def paint(self, painter: QPainter, option, index):
        _draw_background(painter, option, index)
        status = index.data(StatusRole)
        percent = index.data(PercentRole)
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        if status not in (Status.RUNNING, Status.DONE):
            return
        t = theme.current()
        if status == Status.DONE:
            percent, text, color = 100.0, "완료", t.success
        else:
            color = t.accent
            if percent is None:
                text = text or "준비 중…"

        r = option.rect.adjusted(PAD, 0, -PAD, 0)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = _small(option.font, -1)
        painter.setFont(small)
        fm = painter.fontMetrics()
        bar_h = 6
        top = r.top() + (r.height() - bar_h - 4 - fm.height()) // 2
        track = QRectF(r.left(), top, r.width(), bar_h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t.track))
        painter.drawRoundedRect(track, bar_h / 2, bar_h / 2)
        if percent:
            fill = QRectF(track.left(), track.top(), max(bar_h, track.width() * min(percent, 100) / 100), bar_h)
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(fill, bar_h / 2, bar_h / 2)
        painter.setPen(QPen(QColor(t.muted)))
        text_rect = QRect(r.left(), int(track.bottom()) + 4, r.width(), fm.height())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         fm.elidedText(text, Qt.TextElideMode.ElideRight, r.width()))
        painter.restore()


def status_color(status: Status | None) -> str:
    t = theme.current()
    return {
        Status.RUNNING: t.accent,
        Status.DONE: t.success,
        Status.FAILED: t.danger,
        Status.SKIPPED: t.warning,
    }.get(status, t.muted)


class StatusDelegate(QStyledItemDelegate):
    """상태를 색 있는 둥근 칩으로 그린다."""

    def paint(self, painter: QPainter, option, index):
        _draw_background(painter, option, index)
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        color = status_color(index.data(StatusRole))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = _small(option.font, -1, bold=True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        r = option.rect.adjusted(PAD, 0, -PAD, 0)
        w = min(r.width(), fm.horizontalAdvance(text) + 20)
        h = fm.height() + 8
        chip = QRectF(r.left(), r.top() + (r.height() - h) / 2, w, h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.tint(color, 0.14))
        painter.drawRoundedRect(chip, h / 2, h / 2)
        painter.setPen(QColor(color))
        painter.drawText(chip, Qt.AlignmentFlag.AlignCenter,
                         fm.elidedText(text, Qt.TextElideMode.ElideRight, int(chip.width()) - 12))
        painter.restore()


class QueueView(QTableView):
    """비어 있을 때 안내 문구를 보여주는 표."""

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.model() is not None and self.model().rowCount() == 0:
            t = theme.current()
            p = QPainter(self.viewport())
            r = self.viewport().rect()
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(t.text))
            p.drawText(r.adjusted(0, -24, 0, -24), Qt.AlignmentFlag.AlignCenter, "대기열이 비어 있습니다")
            p.setFont(self.font())
            p.setPen(QColor(t.muted))
            p.drawText(r.adjusted(0, 8, 0, 8), Qt.AlignmentFlag.AlignCenter,
                       "URL을 붙여넣고 [목록에 추가]를 누르세요")
            p.end()
