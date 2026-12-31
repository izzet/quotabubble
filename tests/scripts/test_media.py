"""The marketing scripts use private widget APIs, so render them to catch UI changes."""

from __future__ import annotations

import importlib
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from quotabubble.app.settings import Settings
from quotabubble.presentation.builder import build_bubble_view

SCRIPTS = Path(__file__).parents[2] / "scripts"


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch, qapp: object):
    monkeypatch.syspath_prepend(str(SCRIPTS))

    def load(name: str):
        sys.modules.pop(name, None)
        return importlib.import_module(name)

    return load


def _codex_session(demo, minutes: int):
    now = datetime.now(tz=UTC)
    view = build_bubble_view(demo.demo_state(minutes, now).ordered(), Settings(), now=now)
    codex = next(provider for provider in view.providers if provider.name == "Codex")
    return codex.expanded_metrics[0]


def test_demo_captions_match_what_the_app_shows(script) -> None:
    demo = script("make_demo")

    warning = _codex_session(demo, 80)  # "Still green, but on course to run out"
    assert (warning.tone, warning.projected_tone) == ("ok", "critical")

    ease_off = _codex_session(demo, 120)  # "About an hour left ... reset is 3 hours away"
    assert ease_off.pace_tooltip in {f"Hits 100% in ~{m}m" for m in range(55, 61)}
    assert ease_off.reset_text == "3h"


def test_demo_renders_across_its_timeline(script) -> None:
    demo = script("make_demo")
    animation = demo.Demo()

    for t in (0.0, 2.5, 7.0, demo.POSTER_TIME, demo.DURATION - 0.05):
        image = animation.frame(t)
        assert (image.width(), image.height()) == animation.pixel_size


def test_images_are_written(script, tmp_path: Path) -> None:
    script("make_screenshots").build(tmp_path)
    script("make_social").build(tmp_path)
    script("make_store_screenshots").build(tmp_path / "store")

    written = sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*.png"))
    assert written == [
        "assets/og.png",
        "assets/screenshot-compact.png",
        "assets/screenshot-expanded.png",
        "build/social/github-preview.png",
        "build/social/square.png",
        "store/1-compact.png",
        "store/2-expanded.png",
        "store/3-pace.png",
        "store/4-alerts.png",
        "website/public/og.png",
        "website/public/screenshot-compact.png",
        "website/public/screenshot-expanded.png",
    ]
