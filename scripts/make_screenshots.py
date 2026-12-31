"""Compact and expanded screenshots used by the website."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from media_common import ROOT, lineup_state, render_widget, save, showcase_state
from PySide6.QtWidgets import QApplication

from quotabubble.app.settings import Settings
from quotabubble.ui.bubble import BubbleWindow


def build(root: Path = ROOT) -> None:
    now = datetime.now(tz=UTC)
    directories = (root / "assets", root / "website" / "public")
    scale = 3  # stays sharp on high-density screens

    window = BubbleWindow(lineup_state(now), Settings(position=(0, 0)))
    compact = render_widget(window, scale)
    for directory in directories:
        save(compact, directory / "screenshot-compact.png")

    window = BubbleWindow(showcase_state(now), Settings(position=(0, 0)))
    window._toggle_expanded()
    window._apply_size()
    expanded = render_widget(window, scale)
    for directory in directories:
        save(expanded, directory / "screenshot-expanded.png")


if __name__ == "__main__":
    QApplication.instance() or QApplication([])
    build()
