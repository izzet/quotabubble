from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from quotabubble.app.notification_policy import NotificationPolicy
from quotabubble.app.settings import Settings
from quotabubble.providers.base import AvailableResets, ProviderStatus, UsageSnapshot

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def _snapshot(
    expires_in: timedelta | None,
    *,
    count: int = 1,
    provider: str = "claude",
    status: ProviderStatus = ProviderStatus.OK,
) -> UsageSnapshot:
    resets = AvailableResets(
        count=count, earliest_expiry=None if expires_in is None else NOW + expires_in
    )
    return UsageSnapshot(
        provider=provider,
        display_name=provider.title(),
        status=status,
        resets=resets,
    )


def _policy(tmp_path: Path, **settings: object) -> NotificationPolicy:
    return NotificationPolicy(Settings(**settings), tmp_path / "notifications.json")


def test_no_reminder_before_the_first_lead_time(tmp_path: Path) -> None:
    policy = _policy(tmp_path)

    assert policy.process_snapshot(_snapshot(timedelta(hours=49)), now=NOW) == []


def test_reminds_at_48_hours_then_at_24_hours_once_each(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    snapshot = _snapshot(timedelta(hours=50))

    first = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=3))
    repeat = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=4))
    second = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=27))
    second_repeat = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=28))

    assert len(first) == 1
    assert first[0].urgency == "normal"
    assert "1 available reset," in first[0].message
    assert "earliest expires in 1d 23h" in first[0].message
    assert repeat == []
    assert len(second) == 1
    assert second[0].urgency == "critical"
    assert "earliest expires in 23h" in second[0].message
    assert second_repeat == []


def test_a_final_reminder_follows_at_3_hours(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    snapshot = _snapshot(timedelta(hours=10))

    first = policy.process_snapshot(snapshot, now=NOW)
    quiet = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=6))
    last = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=7, minutes=30))
    after = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=9))

    assert [len(first), len(quiet), len(last), len(after)] == [1, 0, 1, 0]
    assert "earliest expires in 2h 30m" in last[0].message
    assert last[0].urgency == "critical"


def test_only_one_reminder_when_both_lead_times_are_already_due(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    snapshot = _snapshot(timedelta(hours=10))

    first = policy.process_snapshot(snapshot, now=NOW)
    later = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=1))

    assert len(first) == 1
    assert first[0].urgency == "critical"
    assert later == []


def test_reminders_replace_each_other_and_expire_with_the_reset(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    snapshot = _snapshot(timedelta(hours=50))

    (first,) = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=3))
    (second,) = policy.process_snapshot(snapshot, now=NOW + timedelta(hours=27))

    assert first.key == second.key == "claude:reset-expiry"
    assert first.expires_at == second.expires_at == NOW + timedelta(hours=50)


def test_message_names_the_provider_and_pluralises_the_count(tmp_path: Path) -> None:
    policy = _policy(tmp_path)

    events = policy.process_snapshot(_snapshot(timedelta(hours=20), count=3), now=NOW)

    assert events[0].title == "QuotaBubble — Claude"
    assert events[0].message == "Claude: 3 available resets, earliest expires in 20h"


def test_a_different_earliest_reset_is_reminded_afresh(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    assert len(policy.process_snapshot(_snapshot(timedelta(hours=20)), now=NOW)) == 1

    # The expiring reset was used, so the next one (also within 24h) is now earliest.
    events = policy.process_snapshot(_snapshot(timedelta(hours=23)), now=NOW)

    assert len(events) == 1


def test_clearing_the_resets_forgets_the_reminders(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    expiring = _snapshot(timedelta(hours=20))
    assert len(policy.process_snapshot(expiring, now=NOW)) == 1

    policy.process_snapshot(_snapshot(None, count=0), now=NOW)

    assert len(policy.process_snapshot(expiring, now=NOW)) == 1


def test_no_reminder_without_resets_or_for_an_already_expired_reset(tmp_path: Path) -> None:
    policy = _policy(tmp_path)

    no_resets = UsageSnapshot(provider="claude", display_name="Claude")
    zero_count = _snapshot(timedelta(hours=5), count=0)
    expired = _snapshot(timedelta(hours=-1))

    assert policy.process_snapshot(no_resets, now=NOW) == []
    assert policy.process_snapshot(zero_count, now=NOW) == []
    assert policy.process_snapshot(expired, now=NOW) == []


def test_providers_are_tracked_independently(tmp_path: Path) -> None:
    policy = _policy(tmp_path)

    claude = policy.process_snapshot(_snapshot(timedelta(hours=20)), now=NOW)
    codex = policy.process_snapshot(_snapshot(timedelta(hours=20), provider="codex"), now=NOW)

    assert len(claude) == 1
    assert len(codex) == 1


def test_disabled_setting_sends_nothing_and_does_not_consume_the_reminder(
    tmp_path: Path,
) -> None:
    policy = _policy(tmp_path, notify_reset_expiry=False)
    snapshot = _snapshot(timedelta(hours=20))
    assert policy.process_snapshot(snapshot, now=NOW) == []

    policy.set_settings(Settings(notify_reset_expiry=True))

    assert len(policy.process_snapshot(snapshot, now=NOW)) == 1


def test_custom_lead_times(tmp_path: Path) -> None:
    policy = _policy(tmp_path, reset_expiry_hours=[6])

    assert policy.process_snapshot(_snapshot(timedelta(hours=20)), now=NOW) == []
    assert len(policy.process_snapshot(_snapshot(timedelta(hours=5)), now=NOW)) == 1


def test_naive_expiry_is_treated_as_utc(tmp_path: Path) -> None:
    policy = _policy(tmp_path)
    expiry = (NOW + timedelta(hours=20)).replace(tzinfo=None)
    naive = AvailableResets(count=1, earliest_expiry=expiry)
    snapshot = UsageSnapshot(provider="claude", display_name="Claude", resets=naive)

    assert len(policy.process_snapshot(snapshot, now=NOW)) == 1


def test_stale_or_unhealthy_snapshots_are_ignored(tmp_path: Path) -> None:
    policy = _policy(tmp_path)

    stale = _snapshot(timedelta(hours=20)).model_copy(update={"stale": True})
    expired = _snapshot(timedelta(hours=20), status=ProviderStatus.EXPIRED)

    assert policy.process_snapshot(stale, now=NOW) == []
    assert [e.urgency for e in policy.process_snapshot(expired, now=NOW)] == ["critical"]


def test_reminders_survive_a_restart(tmp_path: Path) -> None:
    snapshot = _snapshot(timedelta(hours=20))
    assert len(_policy(tmp_path).process_snapshot(snapshot, now=NOW)) == 1

    restarted = _policy(tmp_path)

    assert restarted.process_snapshot(snapshot, now=NOW) == []


def test_defaults_are_48_24_and_3_hours() -> None:
    settings = Settings()

    assert settings.notify_reset_expiry is True
    assert settings.reset_expiry_hours == [48, 24, 3]
