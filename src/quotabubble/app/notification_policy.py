from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from quotabubble.app.cache import CACHE_DIR
from quotabubble.app.settings import Settings
from quotabubble.presentation.formatting import format_reset
from quotabubble.providers.base import ProviderStatus, UsageSnapshot, UsageWindow, snapshot_windows
from quotabubble.utils import write_text_atomic

logger = logging.getLogger(__name__)
NOTIFICATIONS_CACHE_FILE = CACHE_DIR / "notifications.json"

# How long a notification stays in the notification center before it is no longer useful.
# State changes (recovered, reset) are only news for a while; alerts last until the quota
# window they are about resets, but never for less than the minimum.
INFO_LIFETIME = timedelta(hours=12)
ALERT_LIFETIME = timedelta(hours=24)
MIN_ALERT_LIFETIME = timedelta(hours=1)


class WindowNotificationState(BaseModel):
    last_used_pct: float | None = None
    fired_thresholds: list[int] = Field(default_factory=list)
    depleted_notified: bool = False


class ResetExpiryState(BaseModel):
    expires_at: datetime | None = None
    fired_hours: list[int] = Field(default_factory=list)


class NotificationState(BaseModel):
    windows: dict[str, WindowNotificationState] = Field(default_factory=dict)
    reset_expiry: dict[str, ResetExpiryState] = Field(default_factory=dict)
    provider_expired: dict[str, bool] = Field(default_factory=dict)


class NotificationEvent(BaseModel):
    title: str
    message: str
    urgency: Literal["normal", "critical"] = "normal"
    # Notifications with the same key replace one another, so the notification center
    # shows the latest state of a window instead of every state it went through.
    key: str | None = None
    # When the notification stops being useful and can be removed.
    expires_at: datetime | None = None


def _alert_expiry(resets_at: datetime | None, now: datetime) -> datetime:
    """An alert is obsolete once its window resets."""
    if resets_at is None:
        return now + ALERT_LIFETIME
    if resets_at.tzinfo is None:
        resets_at = resets_at.replace(tzinfo=UTC)
    return max(resets_at, now + MIN_ALERT_LIFETIME)


def load_notification_state(path: Path | None = None) -> NotificationState:
    try:
        raw = json.loads((path or NOTIFICATIONS_CACHE_FILE).read_text(encoding="utf-8"))
        return (
            NotificationState.model_validate(raw) if isinstance(raw, dict) else NotificationState()
        )
    except (OSError, ValueError):
        return NotificationState()


def save_notification_state(state: NotificationState, path: Path | None = None) -> None:
    write_text_atomic(path or NOTIFICATIONS_CACHE_FILE, state.model_dump_json(indent=2))


class NotificationPolicy:
    def __init__(self, settings: Settings, path: Path | None = None) -> None:
        self._settings, self._path, self._state = settings, path, load_notification_state(path)

    def set_settings(self, settings: Settings) -> None:
        self._settings = settings

    def process_snapshot(
        self, snapshot: UsageSnapshot, now: datetime | None = None
    ) -> list[NotificationEvent]:
        if snapshot.stale or snapshot.status is ProviderStatus.LOADING:
            return []
        now = now or datetime.now(UTC)
        events: list[NotificationEvent] = []
        title = f"QuotaBubble — {snapshot.display_name}"
        status_key = f"{snapshot.provider}:status"
        if snapshot.status is ProviderStatus.EXPIRED:
            if not self._state.provider_expired.get(snapshot.provider, False):
                if self._settings.notify_status:
                    events.append(
                        NotificationEvent(
                            title=title,
                            message=f"{snapshot.display_name}: quota depleted or rate limited",
                            urgency="critical",
                            key=status_key,
                            expires_at=now + ALERT_LIFETIME,
                        )
                    )
                self._state.provider_expired[snapshot.provider] = True
                self._persist()
            return events
        if snapshot.status is not ProviderStatus.OK:
            return events
        if self._state.provider_expired.get(snapshot.provider, False):
            if self._settings.notify_status:
                events.append(
                    NotificationEvent(
                        title=title,
                        message=f"{snapshot.display_name}: service recovered",
                        key=status_key,
                        expires_at=now + INFO_LIFETIME,
                    )
                )
            self._state.provider_expired[snapshot.provider] = False
        thresholds = self._settings.effective_thresholds(snapshot.provider)
        for window in snapshot_windows(snapshot):
            state = self._state.windows.setdefault(
                f"{snapshot.provider}:{window.key or window.label}", WindowNotificationState()
            )
            events.extend(self._process_window(snapshot, window, state, thresholds, now))
        events.extend(self._process_reset_expiry(snapshot, now))
        self._persist()
        return events

    def _process_reset_expiry(
        self, snapshot: UsageSnapshot, now: datetime
    ) -> list[NotificationEvent]:
        """Remind once per lead time before the earliest available reset expires."""
        resets = snapshot.resets
        expires_at = resets.earliest_expiry if resets and resets.count > 0 else None
        if expires_at is None:
            self._state.reset_expiry.pop(snapshot.provider, None)
            return []
        if not self._settings.notify_reset_expiry:
            return []
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        state = self._state.reset_expiry.setdefault(snapshot.provider, ResetExpiryState())
        if state.expires_at != expires_at:
            # A different reset is now the earliest one, so remind about it afresh.
            state.expires_at, state.fired_hours = expires_at, []
        remaining = expires_at - now
        if remaining <= timedelta(0):
            return []
        due = [
            hours
            for hours in sorted(set(self._settings.reset_expiry_hours))
            if remaining <= timedelta(hours=hours) and hours not in state.fired_hours
        ]
        if not due:
            return []
        # Several lead times can be due at once (for example on first launch):
        # send one reminder for the closest one and mark them all as sent.
        state.fired_hours.extend(due)
        noun = "reset" if resets.count == 1 else "resets"
        when = format_reset(expires_at, now=now)
        return [
            NotificationEvent(
                title=f"QuotaBubble — {snapshot.display_name}",
                message=(
                    f"{snapshot.display_name}: {resets.count} available {noun}, "
                    f"earliest expires in {when}"
                ),
                urgency="critical" if due[0] <= 24 else "normal",
                key=f"{snapshot.provider}:reset-expiry",
                expires_at=expires_at,
            )
        ]

    def _process_window(
        self,
        snapshot: UsageSnapshot,
        window: UsageWindow,
        state: WindowNotificationState,
        thresholds: list[int],
        now: datetime,
    ) -> list[NotificationEvent]:
        events: list[NotificationEvent] = []
        current, previous = window.used_pct, state.last_used_pct
        title = f"QuotaBubble — {snapshot.display_name}"
        key = f"{snapshot.provider}:{window.key or window.label}"
        alert_expiry = _alert_expiry(window.resets_at, now)
        if previous is not None and previous > 0 and current == 0:
            if self._settings.notify_status:
                events.append(
                    NotificationEvent(
                        title=title,
                        message=f"{snapshot.display_name} ({window.label}): quota reset (0% used)",
                        key=key,
                        expires_at=now + INFO_LIFETIME,
                    )
                )
            state.fired_thresholds.clear()
            state.depleted_notified = False
        elif state.depleted_notified and current < 100:
            if self._settings.notify_status:
                message = (
                    f"{snapshot.display_name} ({window.label}): quota recovered "
                    f"({round(current)}% used)"
                )
                events.append(
                    NotificationEvent(
                        title=title,
                        message=message,
                        key=key,
                        expires_at=now + INFO_LIFETIME,
                    )
                )
            state.depleted_notified = False
        state.fired_thresholds = [
            threshold for threshold in state.fired_thresholds if threshold <= current
        ]
        if current >= 100:
            if not state.depleted_notified:
                if self._settings.notify_status:
                    message = (
                        f"{snapshot.display_name} ({window.label}): quota depleted "
                        "(100% used)"
                    )
                    events.append(
                        NotificationEvent(
                            title=title,
                            message=message,
                            urgency="critical",
                            key=key,
                            expires_at=alert_expiry,
                        )
                    )
                state.depleted_notified = True
            state.fired_thresholds = sorted(set(state.fired_thresholds) | set(thresholds))
        elif self._settings.notify_usage:
            crossed = [
                threshold
                for threshold in sorted(thresholds)
                if current >= threshold
                and threshold not in state.fired_thresholds
                and (previous is None or previous < threshold)
            ]
            if crossed:
                highest = max(crossed)
                message = (
                    f"{snapshot.display_name} ({window.label}): "
                    f"{round(current)}% quota used"
                )
                events.append(
                    NotificationEvent(
                        title=title,
                        message=message,
                        urgency="critical" if highest >= 90 else "normal",
                        key=key,
                        expires_at=alert_expiry,
                    )
                )
                state.fired_thresholds.extend(crossed)
        state.last_used_pct = current
        return events

    def _persist(self) -> None:
        try:
            save_notification_state(self._state, self._path)
        except Exception:
            logger.exception("Failed to persist notification state")
