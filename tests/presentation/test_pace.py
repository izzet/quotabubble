from __future__ import annotations

from datetime import UTC, datetime, timedelta

from quotabubble.presentation.formatting import format_duration
from quotabubble.presentation.pace import (
    infer_window_seconds,
    project_pace,
    tone_for_percent,
)
from quotabubble.providers.base import UsageWindow


def test_format_duration_variants() -> None:
    assert format_duration(30) == "<1m"
    assert format_duration(60) == "1m"
    assert format_duration(45 * 60) == "45m"
    assert format_duration(2 * 3_600) == "2h"
    assert format_duration(2 * 3_600 + 30 * 60) == "2h 30m"
    assert format_duration(3 * 86_400) == "3d"
    assert format_duration(3 * 86_400 + 4 * 3_600) == "3d 4h"


def test_infer_window_seconds() -> None:
    assert (
        infer_window_seconds(UsageWindow(label="Custom", used_pct=10, window_seconds=3600)) == 3600
    )
    assert infer_window_seconds(UsageWindow(key="session", label="5h", used_pct=10)) == 18_000
    assert infer_window_seconds(UsageWindow(key="rolling", label="5h", used_pct=10)) == 18_000
    assert infer_window_seconds(UsageWindow(key="weekly", label="Weekly", used_pct=10)) == 604_800
    assert (
        infer_window_seconds(UsageWindow(key="weekly_scoped.opus", label="Opus", used_pct=10))
        == 604_800
    )
    assert (
        infer_window_seconds(UsageWindow(key="monthly", label="Monthly", used_pct=10)) == 2_592_000
    )
    assert infer_window_seconds(UsageWindow(key="credits", label="Credits", used_pct=10)) is None


def test_project_pace_skips_warmup_and_invalid_states() -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

    # Under 5% elapsed (10 min of 5h = 3.3%) -> warm-up guard suppresses projection
    early = UsageWindow(
        key="session", label="5h", used_pct=20.0, resets_at=now + timedelta(hours=4, minutes=50)
    )
    assert project_pace(early, now=now) is None

    # 0% used -> no trend to project
    zero = UsageWindow(key="session", label="5h", used_pct=0.0, resets_at=now + timedelta(hours=2))
    assert project_pace(zero, now=now) is None

    # 100% used -> bar already full
    full = UsageWindow(
        key="session", label="5h", used_pct=100.0, resets_at=now + timedelta(hours=2)
    )
    assert project_pace(full, now=now) is None

    # No reset time
    assert project_pace(UsageWindow(key="session", label="5h", used_pct=40.0), now=now) is None

    # Reset already passed
    past = UsageWindow(
        key="session", label="5h", used_pct=40.0, resets_at=now - timedelta(minutes=1)
    )
    assert project_pace(past, now=now) is None

    # Reset beyond window duration (clock skew)
    skew = UsageWindow(key="session", label="5h", used_pct=40.0, resets_at=now + timedelta(hours=6))
    assert project_pace(skew, now=now) is None

    # Unknown duration
    unknown = UsageWindow(
        key="credits", label="Credits", used_pct=40.0, resets_at=now + timedelta(hours=2)
    )
    assert project_pace(unknown, now=now) is None


def test_project_pace_tones_and_tooltips_under_100() -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

    # Halfway through 5h window (2.5h elapsed, 2.5h left)
    green = UsageWindow(
        key="session", label="5h", used_pct=20.0, resets_at=now + timedelta(hours=2, minutes=30)
    )
    pace_green = project_pace(green, now=now)
    assert pace_green is not None
    assert pace_green.tone == "ok"
    assert round(pace_green.projected_pct) == 40
    assert pace_green.projected_fraction == 0.4
    assert pace_green.eta_seconds is None
    assert pace_green.tooltip == "At current pace: ~40% by reset"

    amber = UsageWindow(
        key="session", label="5h", used_pct=36.0, resets_at=now + timedelta(hours=2, minutes=30)
    )
    pace_amber = project_pace(amber, now=now)
    assert pace_amber is not None
    assert pace_amber.tone == "warning"
    assert round(pace_amber.projected_pct) == 72
    assert pace_amber.tooltip == "At current pace: ~72% by reset"

    red = UsageWindow(
        key="session", label="5h", used_pct=45.0, resets_at=now + timedelta(hours=2, minutes=30)
    )
    pace_red = project_pace(red, now=now)
    assert pace_red is not None
    assert pace_red.tone == "critical"
    assert round(pace_red.projected_pct) == 90
    assert pace_red.tooltip == "At current pace: ~90% by reset"


def test_project_pace_projected_depletion_calculates_eta() -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    # 1h elapsed out of 5h (20% elapsed), 40% used -> rate = 40%/h -> remaining 60% takes 1.5h
    window = UsageWindow(
        key="session", label="5h", used_pct=40.0, resets_at=now + timedelta(hours=4)
    )

    pace = project_pace(window, now=now)

    assert pace is not None
    assert pace.projected_pct == 200.0
    assert pace.projected_fraction == 1.0
    assert pace.tone == "critical"
    assert pace.eta_seconds == 5_400.0
    assert pace.tooltip == "At current pace: hits 100% in ~1h 30m"


def test_project_pace_never_downgrades_critical_severity() -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    # Even if provider flags severity="critical" at 87% with 92% elapsed (projected ~95%)
    window = UsageWindow(
        key="session",
        label="5h",
        used_pct=87.0,
        severity="critical",
        resets_at=now + timedelta(minutes=24),
    )

    pace = project_pace(window, now=now)

    assert pace is not None
    assert tone_for_percent(window.used_pct, severity=window.severity) == "critical"
    assert pace.tone == "critical"


def test_project_pace_accepts_naive_datetimes_and_explicit_window_seconds() -> None:
    now = datetime(2026, 12, 20, 12, 0)
    window = UsageWindow(
        key="custom",
        label="Custom",
        used_pct=30.0,
        resets_at=now + timedelta(hours=5),
        window_seconds=10 * 3_600,
    )

    pace = project_pace(window, now=now)

    assert pace is not None
    assert round(pace.projected_pct) == 60
    assert pace.tone == "warning"
