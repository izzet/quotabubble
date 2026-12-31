from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_cache_path
from PySide6.QtCore import QBuffer, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


@dataclass(frozen=True)
class IconPalette:
    tile: tuple[int, int, int]
    arc: tuple[int, int, int]
    track: tuple[int, int, int, int]


# The app and tray icon: a dark tile with a green arc.
APP_PALETTE = IconPalette(tile=(22, 22, 26), arc=(94, 197, 132), track=(255, 255, 255, 55))
# The Windows notification icon. Windows inverts icons it thinks are too dark for the dark
# toast background (the dark tile came out as a light plate with a magenta ring), so toasts
# use a light tile that is drawn as designed.
TOAST_PALETTE = IconPalette(tile=(236, 236, 240), arc=(40, 150, 90), track=(0, 0, 0, 40))


def _pixmap(size: int, palette: IconPalette = APP_PALETTE) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    margin = size * 0.06
    body = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(*palette.tile))
    painter.drawRoundedRect(body, size * 0.28, size * 0.28)

    ring = body.adjusted(size * 0.22, size * 0.22, -size * 0.22, -size * 0.22)
    pen = QPen(QColor(*palette.track), size * 0.11)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    painter.setPen(pen)
    painter.drawArc(ring, 90 * 16, -360 * 16)
    pen.setColor(QColor(*palette.arc))
    painter.setPen(pen)
    painter.drawArc(ring, 90 * 16, -252 * 16)

    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in ICO_SIZES:
        icon.addPixmap(_pixmap(size))
    return icon


def _ico_bytes(palette: IconPalette = APP_PALETTE) -> bytes:
    images: list[tuple[int, bytes]] = []
    for size in ICO_SIZES:
        buffer = QBuffer()
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        _pixmap(size, palette).toImage().save(buffer, "PNG")
        images.append((size, bytes(buffer.data())))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    data = bytearray()
    for size, blob in images:
        dimension = 0 if size >= 256 else size
        entries.extend(
            struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(blob), offset)
        )
        offset += len(blob)
        data.extend(blob)
    return header + bytes(entries) + bytes(data)


def app_icon_path(cache_dir: Path | None = None) -> Path | None:
    target = (cache_dir or user_cache_path("quotabubble", appauthor=False)) / "app-icon.ico"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_ico_bytes())
    return target


def toast_icon_path(cache_dir: Path | None = None) -> Path:
    """The icon file Windows shows in notifications (see TOAST_PALETTE).

    Windows caches a notification icon per app identity, so changing this icon only takes
    effect under a new AppUserModelID.
    """
    target = (cache_dir or user_cache_path("quotabubble", appauthor=False)) / "toast-icon.ico"
    data = _ico_bytes(TOAST_PALETTE)
    if not target.exists() or target.read_bytes() != data:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return target

