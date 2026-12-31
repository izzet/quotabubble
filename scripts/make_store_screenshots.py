"""1920x1080 Microsoft Store screenshots. Upload them by hand in Partner Center.

Each image shows one piece of the app, large and centred, with at most a short label and no
logo. The expanded view runs off the bottom edge so that it can stay large. Microsoft notes
that the Store may lay text over the bottom third of a screenshot. `captions.txt` holds the
captions to paste into Partner Center. `--plain` leaves the labels out.
"""

from __future__ import annotations

import argparse
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from media_common import (
    ACCENT,
    BUILD,
    TEXT,
    TEXT_SOFT,
    app_state,
    paint_cursor,
    paint_glow,
    render_tooltip,
    render_widget,
    save,
    smooth,
    window,
)
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication, QGroupBox

from quotabubble.app.notification_policy import NotificationEvent, NotificationPolicy
from quotabubble.app.settings import Settings
from quotabubble.app.state import AppState
from quotabubble.providers.base import AvailableResets, Credits, UsageSnapshot
from quotabubble.ui.bubble import BubbleWindow
from quotabubble.ui.icon import _pixmap
from quotabubble.ui.panel import PADDING, expanded_metric_tooltip_at
from quotabubble.ui.settings_dialog import SettingsDialog

WIDTH, HEIGHT = 1920, 1080
CONTENT_HEIGHT = 760  # tallest a centred piece of the app may be
TOAST_WIDTH, TOAST_HEIGHT = 364, 100  # a Windows notification, in logical pixels
CONTENT_WIDTH = 1100  # shared, so the compact and expanded bubbles come out the same size
BLEED_TOP = 100  # the expanded view is taller than the image and is cut at the bottom
MARGIN = 100
TEXT_WIDTH = 560

SHOTS = {
    "1-compact": (
        "Every AI limit",
        "Claude, Codex, Copilot,\nCursor and more.",
        "A small always-on-top bubble shows usage for Claude, Codex, Antigravity, Copilot, "
        "Cursor, DeepSeek and more.",
    ),
    "2-expanded": (
        "Click for details",
        "Every window,\nreset and credit.",
        "Click to expand: every usage window, reset countdowns, credits and available resets.",
    ),
    "3-pace": (
        "See it coming",
        "Bars show where\nyou're heading.",
        "Pace projection shows when you are on course to run out before the limit resets.",
    ),
    "4-alerts": (
        "Alerts on\nyour terms",
        "Pick the thresholds\nand reminders.",
        "Get notified at the usage thresholds you choose, when a limit recovers, and before "
        "a reset expires.",
    ),
}

_FIVE_HOUR = ("session", "5h", "5h")
_WEEK = ("weekly", "Weekly", "wk")


def _tool(now: datetime, provider: str, name: str, plan: str, *rows, **extra) -> UsageSnapshot:
    """A provider with one window per (kind, percent used, hours until reset)."""
    windows = [
        window(now, *kind, used, timedelta(hours=hours, seconds=30)) for kind, used, hours in rows
    ]
    return UsageSnapshot(provider=provider, display_name=name, plan=plan, windows=windows, **extra)


def lineup_state(now: datetime) -> AppState:
    """Shown both compact and expanded, so the first two images agree."""
    premium, chat = ("premium", "Premium", "pre"), ("chat", "Chat", "ch")
    auto, api = ("auto", "Auto", "auto"), ("api", "API", "api")
    return app_state(
        _tool(
            now,
            "claude",
            "Claude",
            "Max",
            (_FIVE_HOUR, 22, 2.7),
            (_WEEK, 31, 101),
            credits=Credits(display="$13.59 / $50.00"),
        ),
        _tool(
            now,
            "codex",
            "Codex",
            "Plus",
            (_FIVE_HOUR, 38, 1.8),
            (_WEEK, 44, 70),
            resets=AvailableResets(count=3, earliest_expiry=now + timedelta(days=5, hours=15)),
        ),
        _tool(now, "antigravity", "Antigravity", "Pro", (_FIVE_HOUR, 18, 2.1), (_WEEK, 57, 40)),
        _tool(now, "copilot", "Copilot", "Individual", (premium, 61, 330), (chat, 12, 330)),
        _tool(now, "cursor", "Cursor", "Pro", (auto, 24, 190), (api, 52, 190)),
        UsageSnapshot(
            provider="deepseek", display_name="DeepSeek", credits=Credits(display="$12.40")
        ),
    )


def pace_state(now: datetime) -> AppState:
    return app_state(
        _tool(now, "claude", "Claude", "Max", (_FIVE_HOUR, 12, 2), (_WEEK, 34, 52)),
        _tool(now, "codex", "Codex", "Plus", (_FIVE_HOUR, 67, 3), (_WEEK, 15, 84)),
    )


def _bubble_image(state: AppState, *, expanded: bool, tooltip: bool = False) -> QImage:
    """The bubble at four device pixels per logical pixel, so scaling it down stays sharp."""
    scale = 4
    bubble = BubbleWindow(state, Settings(position=(0, 0)))
    if expanded:
        bubble._expanded = True
        bubble._apply_size()
    image = render_widget(bubble, scale)
    if tooltip:
        providers = bubble._view().providers
        for y in range(bubble.height()):
            hit = expanded_metric_tooltip_at(
                providers, PADDING, bubble.width(), bubble.width() / 2, y
            )
            if hit and hit[0].startswith("Hits"):
                text, rect = hit
                tip = render_tooltip(text, scale)
                x = rect.center().x() - tip.deviceIndependentSize().width() / 2
                painter = QPainter(image)
                painter.drawImage(QPointF(x, rect.bottom() + 4), tip)
                smooth(painter)
                paint_cursor(painter, QPointF(rect.center().x() - 8, rect.center().y() + 1))
                painter.end()
                break
        else:
            raise RuntimeError("the sample data no longer produces a run-out warning")
    image.setDevicePixelRatio(1)
    return image


def _settings_card(scale: int) -> QImage:
    """The Notifications group of the real Settings dialog, on a card of its own."""
    pad = 12
    # No providers, so the dialog never looks up anyone's stored API keys.
    dialog = SettingsDialog(Settings())
    dialog.resize(dialog.sizeHint())
    dialog.layout().activate()
    group = next(box for box in dialog.findChildren(QGroupBox) if box.title() == "Notifications")
    width, height = group.width() + 2 * pad, group.height() + 2 * pad
    image = QImage(width * scale, height * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    content = render_widget(group, scale)
    content.setDevicePixelRatio(1)
    painter = QPainter(image)
    smooth(painter)
    painter.setPen(QPen(QColor("#3a3a44"), scale / 2))
    painter.setBrush(dialog.palette().window())
    painter.drawRoundedRect(QRectF(0, 0, width * scale, height * scale), 10 * scale, 10 * scale)
    painter.drawImage(pad * scale, pad * scale, content)
    painter.end()
    return image


def reset_reminder(now: datetime) -> NotificationEvent:
    """The reminder the app itself would send three hours before a reset expires."""
    snapshot = UsageSnapshot(
        provider="codex",
        display_name="Codex",
        resets=AvailableResets(count=3, earliest_expiry=now + timedelta(hours=3)),
    )
    # A throwaway state file, so the app's record of sent reminders is left alone.
    with tempfile.TemporaryDirectory() as temporary:
        policy = NotificationPolicy(Settings(), path=Path(temporary) / "notifications.json")
        [event] = policy.process_snapshot(snapshot, now)
    return event


def _draw_toast(painter: QPainter, event: NotificationEvent, target: QRectF) -> None:
    """A drawing of a Windows 11 notification: Windows draws the real one, not the app."""
    painter.save()
    _shadow(painter, target, 24)
    painter.translate(target.topLeft())
    painter.scale(target.width() / TOAST_WIDTH, target.width() / TOAST_WIDTH)
    painter.setPen(QPen(QColor("#4a4a52"), 1))
    painter.setBrush(QColor("#2c2c31"))
    painter.drawRoundedRect(QRectF(0, 0, TOAST_WIDTH, TOAST_HEIGHT), 8, 8)
    painter.drawPixmap(QRectF(16, 13, 18, 18), _pixmap(128), QRectF(0, 0, 128, 128))

    def text(rect: QRectF, value: str, size: int, color: str, *, bold: bool = False) -> None:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(color))
        painter.drawText(rect, Qt.TextFlag.TextWordWrap, value)

    text(QRectF(42, 13, 200, 20), "QuotaBubble", 12, "#c8c8cf")
    text(QRectF(TOAST_WIDTH - 30, 11, 16, 20), "\u2715", 12, "#c8c8cf")
    text(QRectF(16, 42, TOAST_WIDTH - 32, 22), event.title, 15, "#ffffff", bold=True)
    text(QRectF(16, 66, TOAST_WIDTH - 32, 30), event.message, 14, "#d2d2d8")
    painter.restore()


def _alerts_image(now: datetime) -> QImage:
    """The alert settings, with a sample reminder laid over their lower right corner."""
    card = _settings_card(5)
    width = card.width() * 0.68
    toast = QRectF(
        card.width() - width + 60, card.height() * 0.8, width, width * TOAST_HEIGHT / TOAST_WIDTH
    )
    image = QImage(
        int(toast.right()) + 40,
        int(toast.bottom()) + 60,
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    smooth(painter)
    painter.drawImage(0, 0, card)
    _draw_toast(painter, reset_reminder(now), toast)
    painter.end()
    return image


def _label(painter: QPainter, title: str, subtitle: str) -> None:
    """Title and one line under it, centred vertically."""
    heading = QFont("Segoe UI", weight=QFont.Weight.DemiBold)
    heading.setPixelSize(76)
    body = QFont("Segoe UI")
    body.setPixelSize(42)
    flags = Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap

    painter.setPen(TEXT)  # Qt measures text as empty while there is no pen

    def height(font: QFont, text: str) -> float:
        painter.setFont(font)
        return painter.boundingRect(QRectF(0, 0, TEXT_WIDTH, HEIGHT), flags, text).height()

    title_height, body_height = height(heading, title), height(body, subtitle)
    y = (HEIGHT - (title_height + 28 + body_height)) / 2
    painter.fillRect(QRectF(MARGIN, y - 36, 72, 8), ACCENT)
    painter.setFont(heading)
    painter.setPen(TEXT)
    painter.drawText(QRectF(MARGIN, y, TEXT_WIDTH, title_height), flags, title)
    painter.setFont(body)
    painter.setPen(TEXT_SOFT)
    painter.drawText(
        QRectF(MARGIN, y + title_height + 28, TEXT_WIDTH, body_height), flags, subtitle
    )


def _shadow(painter: QPainter, rect: QRectF, radius: float) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    for spread in range(40, 0, -1):
        painter.setBrush(QColor(0, 0, 0, 3))
        grown = rect.adjusted(-spread, -spread + 18, spread, spread + 18)
        painter.drawRoundedRect(grown, radius + spread, radius + spread)


def _compose(
    content: QImage, title: str, subtitle: str, *, plain: bool, bleed: bool, shadow: bool
) -> QImage:
    image = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32)
    image.fill(QColor("#131317"))
    painter = QPainter(image)
    smooth(painter)
    paint_glow(painter, WIDTH, HEIGHT, QPointF(WIDTH * 0.7, HEIGHT * 0.25), WIDTH * 0.7, 48)
    left = (WIDTH - CONTENT_WIDTH) / 2 if plain else WIDTH - MARGIN - CONTENT_WIDTH
    area = QRectF(left, (HEIGHT - CONTENT_HEIGHT) / 2, CONTENT_WIDTH, CONTENT_HEIGHT)
    if bleed:
        scale = area.width() / content.width()
    else:
        scale = min(area.width() / content.width(), area.height() / content.height())
    width, height = content.width() * scale, content.height() * scale
    top = BLEED_TOP if bleed else area.center().y() - height / 2
    target = QRectF(area.center().x() - width / 2, top, width, height)
    if shadow:
        _shadow(painter, target, 40)
    painter.drawImage(target, content)
    if not plain:
        _label(painter, title, subtitle)
    painter.end()
    return image


def build(out: Path = BUILD / "store-screenshots", *, plain: bool = False) -> None:
    hints = QGuiApplication.styleHints()
    if hasattr(hints, "setColorScheme"):  # Qt 6.8+: keep the dialog dark on any machine
        hints.setColorScheme(Qt.ColorScheme.Dark)
    now = datetime.now(tz=UTC)
    contents = {
        "1-compact": _bubble_image(lineup_state(now), expanded=False),
        "2-expanded": _bubble_image(lineup_state(now), expanded=True),
        "3-pace": _bubble_image(pace_state(now), expanded=True, tooltip=True),
        "4-alerts": _alerts_image(now),
    }
    captions = []
    for name, (title, subtitle, caption) in SHOTS.items():
        image = _compose(
            contents[name],
            title,
            subtitle,
            plain=plain,
            bleed=name == "2-expanded",
            shadow=name != "4-alerts",
        )
        save(image, out / f"{name}.png")
        captions.append(f"{name}: {caption}")
    (out / "captions.txt").write_text("\n".join(captions) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Microsoft Store screenshots.")
    parser.add_argument("--out", type=Path, default=BUILD / "store-screenshots")
    parser.add_argument("--plain", action="store_true", help="no labels, only the app")
    args = parser.parse_args()
    QApplication.instance() or QApplication([])
    build(args.out, plain=args.plain)


if __name__ == "__main__":
    main()
