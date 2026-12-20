from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from quotabubble.providers.base import UsageWindow

from .formatting import format_duration

WARNING_THRESHOLD = 60.0
CRITICAL_THRESHOLD = 85.0
# Require a brief warm-up into the window so a single prompt right after a
# reset does not extrapolate into an immediate 100% alarm.
MIN_ELAPSED_FRACTION = 0.05

_SESSION_SECONDS = 5 * 3_600
_WEEKLY_SECONDS = 7 * 86_400
_MONTHLY_SECONDS = 30 * 86_400

Tone = Literal["ok", "warning", "critical"]


@dataclass(frozen=True)
class PaceProjection:
    projected_pct: float
    projected_fraction: float
    tone: Tone
    eta_seconds: float | None
    tooltip: str


def tone_for_percent(used_pct: float, *, severity: str | None = None) -> Tone:
    if severity == "critical" or used_pct >= CRITICAL_THRESHOLD:
        return "critical"
    if used_pct >= WARNING_THRESHOLD:
        return "warning"
    return "ok"


def infer_window_seconds(window: UsageWindow) -> int | None:
    if window.window_seconds is not None and window.window_seconds > 0:
        return window.window_seconds
    key = window.key.lower()
    label = window.label.lower()
    if key in ("session", "rolling") or label == "5h":
        return _SESSION_SECONDS
    if key == "weekly" or key.startswith("weekly_scoped.") or label == "weekly":
        return _WEEKLY_SECONDS
    if key == "monthly" or label == "monthly":
        return _MONTHLY_SECONDS
    return None


def project_pace(window: UsageWindow, *, now: datetime | None = None) -> PaceProjection | None:
    """Project end-of-window usage linearly from elapsed time and current usage."""
    if window.resets_at is None:
        return None
    if window.used_pct <= 0 or window.used_pct >= 100:
        return None

    duration = infer_window_seconds(window)
    if duration is None or duration <= 0:
        return None

    resets_at = (
        window.resets_at.replace(tzinfo=UTC)
        if window.resets_at.tzinfo is None
        else window.resets_at
    )
    current = datetime.now(tz=UTC) if now is None else now
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)

    remaining = (resets_at - current).total_seconds()
    if remaining <= 0 or remaining >= duration:
        return None

    elapsed = duration - remaining
    elapsed_fraction = elapsed / duration
    if elapsed_fraction < MIN_ELAPSED_FRACTION:
        return None

    projected_pct = window.used_pct / elapsed_fraction
    projected_fraction = max(0.0, min(1.0, projected_pct / 100.0))
    tone = tone_for_percent(projected_pct, severity=window.severity)

    if projected_pct >= 100.0:
        rate_per_second = window.used_pct / elapsed
        eta_seconds = (100.0 - window.used_pct) / rate_per_second
        tooltip = f"At current pace: hits 100% in ~{format_duration(eta_seconds)}"
    else:
        eta_seconds = None
        tooltip = f"At current pace: ~{round(projected_pct)}% by reset"

    return PaceProjection(
        projected_pct=projected_pct,
        projected_fraction=projected_fraction,
        tone=tone,
        eta_seconds=eta_seconds,
        tooltip=tooltip,
    )
