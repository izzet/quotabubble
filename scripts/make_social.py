"""Social cards: the link preview (og.png), a square post and the GitHub preview."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from media_common import (
    BUILD,
    ROOT,
    TEXT,
    TEXT_SOFT,
    lineup_state,
    paint_glow,
    paint_shadow,
    render_widget,
    save,
    smooth,
)
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from quotabubble.app.settings import Settings
from quotabubble.ui.bubble import BubbleWindow
from quotabubble.ui.icon import _pixmap

TAGLINE = "Your AI usage limits,\nalways in sight."
# The link preview is laid out at this size and scaled for other sizes of the same shape.
WIDTH, HEIGHT = 1200, 630


def _bubble() -> QImage:
    """The compact bubble with every tool, large enough to stay readable in a small preview."""
    window = BubbleWindow(lineup_state(datetime.now(tz=UTC)), Settings(position=(0, 0)))
    image = render_widget(window, 4)
    image.setDevicePixelRatio(1)  # draw it at its full pixel size on the card
    return image


def _card(width: int, height: int) -> tuple[QImage, QPainter]:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor("#131317"))
    painter = QPainter(image)
    smooth(painter)
    paint_glow(painter, width, height, QPointF(width * 0.7, height * 0.25), width * 0.7, 56)
    return image, painter


def _text(
    painter: QPainter,
    rect: QRectF,
    value: str,
    size: int,
    color: QColor,
    *,
    bold: bool = False,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft,
) -> None:
    font = QFont("Segoe UI")
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    painter.setFont(font)
    painter.setPen(color)
    painter.drawText(rect, align | Qt.AlignmentFlag.AlignTop, value)


def _icon(painter: QPainter, x: float, y: float, side: float) -> None:
    painter.drawPixmap(QRectF(x, y, side, side), _pixmap(256), QRectF(0, 0, 256, 256))
    # The icon's tile is as dark as the card, so outline it.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QColor("#4a4a54"))
    inset = side * 0.03
    rect = QRectF(x + inset, y + inset, side - 2 * inset, side - 2 * inset)
    painter.drawRoundedRect(rect, side * 0.22, side * 0.22)


def _place(painter: QPainter, bubble: QImage, x: float, y: float, width: float) -> None:
    target = QRectF(x, y, width, bubble.height() * width / bubble.width())
    paint_shadow(painter, target, 26)
    painter.drawImage(target, bubble)


def landscape(width: int = WIDTH, height: int = HEIGHT) -> QImage:
    """Name and tagline on the left, every tool on the right."""
    image, painter = _card(width, height)
    scale = height / HEIGHT
    painter.translate((width - WIDTH * scale) / 2, 0)
    painter.scale(scale, scale)
    _icon(painter, 64, 148, 88)
    _text(painter, QRectF(60, 258, 500, 90), "QuotaBubble", 66, TEXT, bold=True)
    _text(painter, QRectF(64, 358, 440, 140), TAGLINE, 34, TEXT_SOFT)
    bubble, bubble_width = _bubble(), 620
    top = (HEIGHT - bubble.height() * bubble_width / bubble.width()) / 2
    _place(painter, bubble, WIDTH - 56 - bubble_width, top, bubble_width)
    painter.end()
    return image


def square(side: int = 1080) -> QImage:
    """The same pieces stacked and centred."""
    image, painter = _card(side, side)
    painter.scale(side / 1080, side / 1080)
    centre = Qt.AlignmentFlag.AlignHCenter
    _icon(painter, 248, 110, 84)
    _text(painter, QRectF(354, 102, 560, 100), "QuotaBubble", 72, TEXT, bold=True)
    tagline = TAGLINE.replace("\n", " ")
    _text(painter, QRectF(0, 228, 1080, 60), tagline, 40, TEXT_SOFT, align=centre)
    _place(painter, _bubble(), 60, 340, 960)
    painter.end()
    return image


def build(root: Path = ROOT) -> None:
    og = landscape()
    save(og, root / "assets" / "og.png")
    save(og, root / "website" / "public" / "og.png")
    social = root / BUILD.relative_to(ROOT) / "social"
    save(square(), social / "square.png")
    save(landscape(1280, 640), social / "github-preview.png")


if __name__ == "__main__":
    QApplication.instance() or QApplication([])
    build()
