"""Shared pieces of the marketing image and video scripts.

All usage figures here are made up, so nothing rendered from them shows anyone's real usage.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QImage,
    QPainter,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from quotabubble.app.state import AppState
from quotabubble.providers.base import (
    AvailableResets,
    Credits,
    UsageSnapshot,
    UsageWindow,
)
from quotabubble.ui.bubble import _PaceTooltip

ROOT = Path(__file__).resolve().parent.parent
# Upload-only images (Store listing, social posts). `build/` is git-ignored.
BUILD = ROOT / "build"

BACKGROUND = QColor("#0e0e11")
TEXT = QColor("#ececf1")
TEXT_SOFT = QColor("#b4b4be")
TEXT_DIM = QColor("#9a9aa5")
ACCENT = QColor("#5ec584")

_MONTH_SECONDS = 30 * 86_400
FIVE_HOUR = ("session", "5h", "5h")
WEEK = ("weekly", "Weekly", "wk")


def window(
    now: datetime,
    key: str,
    label: str,
    short: str,
    used: float,
    remaining: timedelta,
    seconds: int | None = None,
) -> UsageWindow:
    return UsageWindow(
        key=key,
        label=label,
        short=short,
        used_pct=used,
        resets_at=now + remaining,
        window_seconds=seconds,
    )


def app_state(*snapshots: UsageSnapshot) -> AppState:
    state = AppState()
    for snapshot in snapshots:
        state.update(snapshot)
    return state


def showcase_state(now: datetime) -> AppState:
    """Every bar state at once: green, amber and red, each with its pace projection."""
    weekly = timedelta(days=1, hours=6, minutes=30)
    month = timedelta(days=18, hours=23, minutes=30)
    return app_state(
        UsageSnapshot(
            provider="claude",
            display_name="Claude",
            plan="Max",
            windows=[
                window(
                    now,
                    "session",
                    "5h",
                    "5h",
                    12.0,
                    timedelta(hours=1, minutes=23, seconds=30),
                ),
                window(now, "weekly", "Weekly", "wk", 90.0, weekly),
                window(now, "weekly_scoped.fable", "Fable", "", 53.0, weekly),
            ],
            credits=Credits(display="$13.59 / $50.00"),
        ),
        UsageSnapshot(
            provider="codex",
            display_name="Codex",
            plan="Plus",
            windows=[
                window(
                    now,
                    "session",
                    "5h",
                    "5h",
                    67.0,
                    timedelta(hours=3, minutes=44, seconds=30),
                ),
                window(
                    now,
                    "weekly",
                    "Weekly",
                    "wk",
                    10.0,
                    timedelta(days=6, hours=21, minutes=30),
                ),
            ],
            resets=AvailableResets(
                count=3, earliest_expiry=now + timedelta(days=5, hours=15, minutes=30)
            ),
        ),
        UsageSnapshot(
            provider="copilot",
            display_name="Copilot",
            plan="Individual",
            windows=[
                window(now, "premium", "Premium", "pre", 5.0, month, _MONTH_SECONDS),
                window(now, "chat", "Chat", "ch", 0.0, month, _MONTH_SECONDS),
            ],
        ),
    )


FIVE_HOUR = ("session", "5h", "5h")
WEEK = ("weekly", "Weekly", "wk")


def tool(now: datetime, provider: str, name: str, plan: str, *rows, **extra) -> UsageSnapshot:
    """A provider with one window per (kind, percent used, hours until reset)."""
    windows = [
        window(now, *kind, used, timedelta(hours=hours, seconds=30)) for kind, used, hours in rows
    ]
    return UsageSnapshot(provider=provider, display_name=name, plan=plan, windows=windows, **extra)


def lineup_state(now: datetime) -> AppState:
    """The full set of tools, shared by the social cards and Store images."""
    premium, chat = ("premium", "Premium", "pre"), ("chat", "Chat", "ch")
    auto, api = ("auto", "Auto", "auto"), ("api", "API", "api")
    return app_state(
        tool(
            now,
            "claude",
            "Claude",
            "Max",
            (FIVE_HOUR, 22, 2.7),
            (WEEK, 31, 101),
            credits=Credits(display="$13.59 / $50.00"),
        ),
        tool(
            now,
            "codex",
            "Codex",
            "Plus",
            (FIVE_HOUR, 38, 1.8),
            (WEEK, 44, 70),
            resets=AvailableResets(count=3, earliest_expiry=now + timedelta(days=5, hours=15)),
        ),
        tool(now, "antigravity", "Antigravity", "Pro", (FIVE_HOUR, 18, 2.1), (WEEK, 57, 40)),
        tool(now, "copilot", "Copilot", "Individual", (premium, 61, 330), (chat, 12, 330)),
        tool(now, "cursor", "Cursor", "Pro", (auto, 24, 190), (api, 52, 190)),
        UsageSnapshot(
            provider="deepseek", display_name="DeepSeek", credits=Credits(display="$12.40")
        ),
    )


def render_widget(widget: QWidget, scale: float = 1.0) -> QImage:
    """Render a widget on a transparent image, `scale` device pixels per logical pixel."""
    image = QImage(widget.size() * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image, QPoint(0, 0))
    return image


def render_tooltip(text: str, scale: float = 1.0) -> QImage:
    """The pace tooltip, sized as `_PaceTooltip.show_text` does, without opening a window."""
    tip = _PaceTooltip()
    tip._text = text
    metrics = QFontMetrics(tip._font())
    width = metrics.horizontalAdvance(text) + tip._PAD_X * 2
    tip.setFixedSize(width, metrics.height() + tip._PAD_Y * 2)
    return render_widget(tip, scale)


def paint_cursor(painter: QPainter, pos: QPointF) -> None:
    """An arrow pointer with its tip at `pos`."""
    points = [(0, 0), (0, 16), (4, 12.5), (7, 19), (10, 17.5), (7, 11.5), (12, 11.5)]
    painter.setPen(QPen(QColor(20, 20, 25), 1.2))
    painter.setBrush(QColor("#ffffff"))
    painter.drawPolygon(QPolygonF([pos + QPointF(x, y) for x, y in points]))


def smooth(painter: QPainter) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)


def paint_glow(
    painter: QPainter, width: int, height: int, center: QPointF, radius: float, alpha: int
) -> None:
    glow = QRadialGradient(center, radius)
    glow.setColorAt(0.0, QColor(94, 197, 132, alpha))
    glow.setColorAt(1.0, QColor(94, 197, 132, 0))
    painter.fillRect(QRect(0, 0, width, height), glow)


def paint_shadow(painter: QPainter, rect: QRectF, radius: float) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    for spread in range(40, 0, -1):
        painter.setBrush(QColor(0, 0, 0, 3))
        grown = rect.adjusted(-spread, -spread + 18, spread, spread + 18)
        painter.drawRoundedRect(grown, radius + spread, radius + spread)


def save(image: QImage, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(path)):
        raise OSError(f"could not write {path}")
    print(f"wrote {path} ({image.width()}x{image.height()})")
