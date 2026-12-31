from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from quotabubble.app.notification_policy import (
    ALERT_LIFETIME,
    INFO_LIFETIME,
    MIN_ALERT_LIFETIME,
    NotificationPolicy,
)
from quotabubble.app.settings import Settings
from quotabubble.providers.base import ProviderStatus, UsageSnapshot, UsageWindow

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def _policy(tmp_path: Path) -> NotificationPolicy:
    return NotificationPolicy(Settings(thresholds=[75, 90]), tmp_path / "notifications.json")


def _snapshot(
    used: float,
    *,
    resets_at: datetime | None = None,
    window: str = "5h",
    provider: str = "claude",
    status: ProviderStatus = ProviderStatus.OK,
) -> UsageSnapshot:
    return UsageSnapshot(
        provider=provider,
        display_name=provider.title(),
        status=status,
        windows=[UsageWindow(label=window, key=window, used_pct=used, resets_at=resets_at)],
    )


def test_window_events_share_one_key_so_the_latest_state_replaces_the_older(
    tmp_path: Path,
) -> None:
    policy = _policy(tmp_path)
    resets = NOW + timedelta(hours=3)
    policy.process_snapshot(_snapshot(10, resets_at=resets), now=NOW)

    crossed = policy.process_snapshot(_snapshot(80, resets_at=resets), now=NOW)
    depleted = policy.process_snapshot(_snapshot(100, resets_at=resets), now=NOW)
    recovered = policy.process_snapshot(_snapshot(40, resets_at=resets), now=NOW)

    keys = {e.key for e in crossed + depleted + recovered}
    assert keys == {"claude:5h"}
    assert len(crossed) == len(depleted) == len(recovered) == 1


def test_different_windows_and_providers_get_different_keys(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    policy.process_snapshot(_snapshot(10), now=NOW)
    policy.process_snapshot(_snapshot(10, window="7d"), now=NOW)
    policy.process_snapshot(_snapshot(10, provider="codex"), now=NOW)

    keys = [
        policy.process_snapshot(_snapshot(80), now=NOW)[0].key,
        policy.process_snapshot(_snapshot(80, window="7d"), now=NOW)[0].key,
        policy.process_snapshot(_snapshot(80, provider="codex"), now=NOW)[0].key,
    ]

    assert keys == ["claude:5h", "claude:7d", "codex:5h"]


def test_an_alert_expires_when_its_window_resets(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    resets = NOW + timedelta(hours=3)
    policy.process_snapshot(_snapshot(10, resets_at=resets), now=NOW)

    (threshold,) = policy.process_snapshot(_snapshot(80, resets_at=resets), now=NOW)
    (depleted,) = policy.process_snapshot(_snapshot(100, resets_at=resets), now=NOW)

    assert threshold.expires_at == resets
    assert depleted.expires_at == resets


def test_an_alert_lives_at_least_the_minimum_even_if_the_reset_is_imminent(
    tmp_path: Path,
) -> None:
    policy = _policy(tmp_path)
    soon = NOW + timedelta(minutes=5)
    policy.process_snapshot(_snapshot(10, resets_at=soon), now=NOW)

    (event,) = policy.process_snapshot(_snapshot(80, resets_at=soon), now=NOW)

    assert event.expires_at == NOW + MIN_ALERT_LIFETIME


def test_an_alert_without_a_known_reset_uses_the_default_lifetime(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    policy.process_snapshot(_snapshot(10), now=NOW)

    (event,) = policy.process_snapshot(_snapshot(80), now=NOW)

    assert event.expires_at == NOW + ALERT_LIFETIME


def test_naive_reset_times_are_treated_as_utc(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    resets = (NOW + timedelta(hours=4)).replace(tzinfo=None)
    policy.process_snapshot(_snapshot(10, resets_at=resets), now=NOW)

    (event,) = policy.process_snapshot(_snapshot(80, resets_at=resets), now=NOW)

    assert event.expires_at == NOW + timedelta(hours=4)


def test_recovery_and_reset_news_expires_sooner_than_alerts(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    resets = NOW + timedelta(days=5)
    policy.process_snapshot(_snapshot(100, resets_at=resets), now=NOW)

    (recovered,) = policy.process_snapshot(_snapshot(50, resets_at=resets), now=NOW)
    (reset,) = policy.process_snapshot(_snapshot(0, resets_at=resets), now=NOW)

    assert recovered.expires_at == NOW + INFO_LIFETIME
    assert reset.expires_at == NOW + INFO_LIFETIME
    assert recovered.key == reset.key == "claude:5h"


def test_provider_status_events_share_a_key(tmp_path: Path) -> None:
    policy = _policy(tmp_path)

    (down,) = policy.process_snapshot(_snapshot(0, status=ProviderStatus.EXPIRED), now=NOW)
    (up,) = policy.process_snapshot(_snapshot(0), now=NOW)

    assert down.key == up.key == "claude:status"
    assert down.expires_at == NOW + ALERT_LIFETIME
    assert up.expires_at == NOW + INFO_LIFETIME
