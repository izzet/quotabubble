"""Social cards: the link preview (og.png), a square post and the GitHub preview."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from media_common import (
    BACKGROUND,
    ROOT,
    TEXT,
    TEXT_DIM,
    paint_glow,
    render_widget,
    save,
    showcase_state,
    smooth,
)
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from quotabubble.app.settings import Settings
from quotabubble.ui.bubble import BubbleWindow
from quotabubble.ui.icon import _pixmap

TAGLINE = "Your AI usage limits, always in sight."
URL = "izzet.github.io/quotabubble"


def _expanded_bubble(height: float) -> QImage:
    window = BubbleWindow(showcase_state(datetime.now(tz=UTC)), Settings(position=(0, 0)))
    window._toggle_expanded()
    window._apply_size()
    image = render_widget(window, height / window.height())
    image.setDevicePixelRatio(1)  # draw it at its full pixel size on the card
    return image


def _card(width: int, height: int) -> tuple[QImage, QPainter]:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(BACKGROUND)
    painter = QPainter(image)
    smooth(painter)
    paint_glow(painter, width, height, QPointF(width * 0.18, -40), width * 0.9, 80)
    return image, painter


def _title(painter: QPainter, left: int, top: int) -> None:
    """Icon, name and tagline, with `top` at the top of the icon."""
    painter.drawPixmap(left, top, _pixmap(96))
    painter.setPen(TEXT)
    heading = QFont("Segoe UI", 54)
    heading.setBold(True)
    painter.setFont(heading)
    painter.drawText(left + 120, top + 64, "QuotaBubble")
    painter.setPen(TEXT_DIM)
    painter.setFont(QFont("Segoe UI", 24))
    painter.drawText(left + 124, top + 110, TAGLINE)


def _url(painter: QPainter, left: int, baseline: int) -> None:
    painter.setPen(QColor("#6f6f79"))
    painter.setFont(QFont("Segoe UI", 18))
    painter.drawText(left, baseline, URL)


def landscape(width: int, height: int) -> QImage:
    image, painter = _card(width, height)
    _title(painter, 80, 88)
    shot = _expanded_bubble(height * 0.5)
    size = shot.deviceIndependentSize()
    painter.drawImage(QPointF(width - size.width() - 80, (height - size.height()) / 2), shot)
    _url(painter, 82, height - 60)
    painter.end()
    return image


def square(side: int = 1080) -> QImage:
    image, painter = _card(side, side)
    _title(painter, (side - 720) // 2, 80)
    shot = _expanded_bubble(side * 0.64)
    size = shot.deviceIndependentSize()
    painter.drawImage(QPointF((side - size.width()) / 2, 240), shot)
    painter.setPen(QColor("#6f6f79"))
    painter.setFont(QFont("Segoe UI", 18))
    painter.drawText(QRectF(0, side - 90, side, 40), Qt.AlignmentFlag.AlignCenter, URL)
    painter.end()
    return image


def build(root: Path = ROOT) -> None:
    og = landscape(1200, 630)
    save(og, root / "assets" / "og.png")
    save(og, root / "website" / "public" / "og.png")
    save(square(), root / "build" / "social" / "square.png")
    save(landscape(1280, 640), root / "build" / "social" / "github-preview.png")


if __name__ == "__main__":
    QApplication.instance() or QApplication([])
    build()
