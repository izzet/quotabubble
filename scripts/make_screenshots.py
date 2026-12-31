"""Compact and expanded screenshots used by the README and the website."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from media_common import ROOT, render_widget, save, showcase_state
from PySide6.QtWidgets import QApplication

from quotabubble.app.settings import Settings
from quotabubble.ui.bubble import BubbleWindow


def build(root: Path = ROOT) -> None:
    window = BubbleWindow(showcase_state(datetime.now(tz=UTC)), Settings(position=(0, 0)))
    directories = (root / "assets", root / "website" / "public")

    compact = render_widget(window)
    for directory in directories:
        save(compact, directory / "screenshot-compact.png")

    window._toggle_expanded()
    window._apply_size()
    expanded = render_widget(window)
    for directory in directories:
        save(expanded, directory / "screenshot-expanded.png")


if __name__ == "__main__":
    QApplication.instance() or QApplication([])
    build()
