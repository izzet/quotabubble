from __future__ import annotations

import struct
from pathlib import Path

from platformdirs import user_cache_path
from PySide6.QtCore import QBuffer, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _pixmap(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    margin = size * 0.06
    body = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(22, 22, 26))
    painter.drawRoundedRect(body, size * 0.28, size * 0.28)

    ring = body.adjusted(size * 0.22, size * 0.22, -size * 0.22, -size * 0.22)
    pen = QPen(QColor(255, 255, 255, 55), size * 0.11)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    painter.setPen(pen)
    painter.drawArc(ring, 90 * 16, -360 * 16)
    pen.setColor(QColor(94, 197, 132))
    painter.setPen(pen)
    painter.drawArc(ring, 90 * 16, -252 * 16)

    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in ICO_SIZES:
        icon.addPixmap(_pixmap(size))
    return icon


def _ico_bytes() -> bytes:
    images: list[tuple[int, bytes]] = []
    for size in ICO_SIZES:
        buffer = QBuffer()
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        _pixmap(size).toImage().save(buffer, "PNG")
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
