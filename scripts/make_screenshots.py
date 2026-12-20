from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from quotabubble.app.settings import Settings
from quotabubble.app.state import AppState
from quotabubble.providers.base import AvailableResets, Credits, UsageSnapshot, UsageWindow
from quotabubble.ui.bubble import BubbleWindow

ROOT = Path(__file__).resolve().parent.parent


def _sample_state(now: datetime) -> AppState:
    state = AppState()
    snapshots = [
        UsageSnapshot(
            provider="claude",
            display_name="Claude",
            plan="Max",
            windows=[
                UsageWindow(
                    key="session",
                    label="5h",
                    short="5h",
                    used_pct=12.0,
                    resets_at=now + timedelta(hours=1, minutes=23, seconds=30),
                ),
                UsageWindow(
                    key="weekly",
                    label="Weekly",
                    short="wk",
                    used_pct=90.0,
                    resets_at=now + timedelta(days=1, hours=6, minutes=30),
                ),
                UsageWindow(
                    key="weekly_scoped.fable",
                    label="Fable",
                    used_pct=53.0,
                    resets_at=now + timedelta(days=1, hours=6, minutes=30),
                ),
            ],
            credits=Credits(display="$13.59 / $50.00"),
        ),
        UsageSnapshot(
            provider="codex",
            display_name="Codex",
            plan="Plus",
            windows=[
                UsageWindow(
                    key="session",
                    label="5h",
                    short="5h",
                    used_pct=67.0,
                    resets_at=now + timedelta(hours=3, minutes=44, seconds=30),
                ),
                UsageWindow(
                    key="weekly",
                    label="Weekly",
                    short="wk",
                    used_pct=10.0,
                    resets_at=now + timedelta(days=6, hours=21, minutes=30),
                ),
            ],
            resets=AvailableResets(
                count=3,
                earliest_expiry=now + timedelta(days=5, hours=15, minutes=30),
            ),
        ),
        UsageSnapshot(
            provider="copilot",
            display_name="Copilot",
            plan="Individual",
            windows=[
                UsageWindow(
                    key="premium",
                    label="Premium",
                    short="pre",
                    used_pct=5.0,
                    resets_at=now + timedelta(days=18, hours=23, minutes=30),
                    window_seconds=30 * 86_400,
                ),
                UsageWindow(
                    key="chat",
                    label="Chat",
                    short="ch",
                    used_pct=0.0,
                    resets_at=now + timedelta(days=18, hours=23, minutes=30),
                    window_seconds=30 * 86_400,
                ),
            ],
        ),
    ]
    for snapshot in snapshots:
        state.update(snapshot)
    return state


def _render_widget(widget: BubbleWindow) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    widget.render(painter, QPoint(0, 0))
    painter.end()
    return image


def build() -> None:
    now = datetime.now(tz=UTC)
    window = BubbleWindow(_sample_state(now), Settings(position=(0, 0)))

    compact = _render_widget(window)
    for target in (
        ROOT / "assets" / "screenshot-compact.png",
        ROOT / "website" / "public" / "screenshot-compact.png",
    ):
        compact.save(str(target))
        print(f"wrote {target} ({compact.width()}x{compact.height()})")

    window._toggle_expanded()
    window._apply_size()
    expanded = _render_widget(window)
    for target in (
        ROOT / "assets" / "screenshot-expanded.png",
        ROOT / "website" / "public" / "screenshot-expanded.png",
    ):
        expanded.save(str(target))
        print(f"wrote {target} ({expanded.width()}x{expanded.height()})")


if __name__ == "__main__":
    QApplication([])
    build()
