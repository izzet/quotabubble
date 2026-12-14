from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

if sys.platform != "linux":
    pytest.skip("D-Bus service is Linux only", allow_module_level=True)

from dbus_fast import MessageType

from quotabubble.app.notification_policy import NotificationEvent
from quotabubble.service.dbus import BUS_NAME, OBJECT_PATH, DbusService


class _Runtime:
    refresh_interval_seconds = 60.0

    def __init__(self) -> None:
        self.refreshes: list[bool] = []
        self.position: tuple[int, int] | None = None

    def refresh(self, *, force: bool = False) -> None:
        self.refreshes.append(force)

    def set_position(self, x: int, y: int) -> None:
        self.position = (x, y)

    def state_json(self) -> str:
        return '{"version":1,"snapshots":[]}'

    def appearance_json(self) -> str:
        return '{"idle_opacity":0.6}'

    def reload_settings(self) -> None:
        self.refreshes.append(False)

    def take_notifications(self) -> list[object]:
        return []


class _Bus:
    def __init__(self) -> None:
        self.exported: tuple[str, object] | None = None
        self.requested_name: str | None = None

    async def connect(self) -> _Bus:
        return self

    def export(self, path: str, interface: object) -> None:
        self.exported = (path, interface)

    async def request_name(self, name: str) -> None:
        self.requested_name = name

    def disconnect(self) -> None:
        pass


def test_service_exports_versioned_interface_and_current_state() -> None:
    runtime = _Runtime()
    bus = _Bus()
    service = DbusService(runtime, bus_factory=lambda: bus)  # type: ignore[arg-type]

    asyncio.run(service.start())

    assert bus.exported is not None
    assert bus.exported[0] == OBJECT_PATH
    assert bus.requested_name == BUS_NAME
    assert service._interface.GetState.__wrapped__(service._interface) == runtime.state_json()

    service.close()
    assert service._bus is None


def test_requested_refresh_runs_in_the_background() -> None:
    runtime = _Runtime()
    service = DbusService(runtime)

    async def request_and_wait() -> None:
        service.request_refresh()
        assert service._refresh_task is not None
        await service._refresh_task

    asyncio.run(request_and_wait())

    assert runtime.refreshes == [True]


def test_requested_settings_reload_refreshes_the_shared_state() -> None:
    runtime = _Runtime()
    service = DbusService(runtime)

    async def reload_and_wait() -> None:
        service.request_settings_reload()
        assert service._refresh_task is not None
        await service._refresh_task

    asyncio.run(reload_and_wait())

    assert runtime.refreshes == [False, True]


def test_interface_declares_appearance_signal() -> None:
    runtime = _Runtime()
    service = DbusService(runtime)

    assert service._interface.AppearanceChanged.__wrapped__(
        service._interface, '{"idle_opacity":0.6}'
    ) == '{"idle_opacity":0.6}'


def test_interface_declares_notification_signal() -> None:
    runtime = _Runtime()
    service = DbusService(runtime)

    assert service._interface.NotificationRaised.__wrapped__(
        service._interface, "QuotaBubble", "Quota warning", "critical"
    ) == ["QuotaBubble", "Quota warning", "critical"]


def test_interface_declares_set_position() -> None:
    runtime = _Runtime()
    service = DbusService(runtime)

    service._interface.SetPosition.__wrapped__(service._interface, 100, 200)
    assert runtime.position == (100, 200)


class _NotifyBus(_Bus):
    """Records Notify and CloseNotification calls and hands out increasing ids."""

    def __init__(self, *, reply_type: MessageType = MessageType.METHOD_RETURN) -> None:
        super().__init__()
        self.notifications: list[list[object]] = []
        self.closed: list[int] = []
        self._reply_type = reply_type
        self._next_id = 41

    async def call(self, message: object) -> object:
        member = message.member  # type: ignore[attr-defined]
        if member == "CloseNotification":
            self.closed.append(message.body[0])  # type: ignore[attr-defined]
            return SimpleNamespace(message_type=MessageType.METHOD_RETURN, body=[])
        self.notifications.append(message.body)  # type: ignore[attr-defined]
        replaces_id = message.body[1]  # type: ignore[attr-defined]
        if replaces_id:
            notification_id = replaces_id
        else:
            self._next_id += 1
            notification_id = self._next_id
        return SimpleNamespace(message_type=self._reply_type, body=[notification_id])


def test_notifications_without_a_key_never_replace_each_other() -> None:
    bus = _NotifyBus()

    async def scenario() -> None:
        service = DbusService(_Runtime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        await service._emit_notification("QuotaBubble", "one", "normal")
        await service._emit_notification("QuotaBubble", "two", "normal")

    asyncio.run(scenario())

    assert [body[1] for body in bus.notifications] == [0, 0]


def test_a_repeated_key_replaces_the_earlier_notification() -> None:
    bus = _NotifyBus()

    async def scenario() -> None:
        service = DbusService(_Runtime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        await service._emit_notification("Claude", "75%", "normal", key="claude:5h")
        await service._emit_notification("Claude", "91%", "critical", key="claude:5h")
        await service._emit_notification("Codex", "75%", "normal", key="codex:5h")

    asyncio.run(scenario())

    first, second, other = bus.notifications
    assert first[1] == 0
    assert second[1] == 42  # the id the server gave the first one
    assert other[1] == 0
    assert second[4] == "91%"


def test_a_notification_is_closed_when_it_expires() -> None:
    bus = _NotifyBus()

    async def scenario() -> DbusService:
        service = DbusService(_Runtime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        soon = datetime.now(UTC) + timedelta(milliseconds=60)
        await service._emit_notification(
            "Claude", "75%", "normal", key="claude:5h", expires_at=soon
        )
        assert bus.closed == []
        await asyncio.sleep(0.3)
        # the closed notification's key is forgotten, so the next event is new
        await service._emit_notification("Claude", "80%", "normal", key="claude:5h")
        return service

    asyncio.run(scenario())

    assert bus.closed == [42]
    assert bus.notifications[1][1] == 0


def test_an_already_expired_notification_is_closed_immediately() -> None:
    bus = _NotifyBus()

    async def scenario() -> None:
        service = DbusService(_Runtime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        past = datetime.now(UTC) - timedelta(hours=1)
        naive = past.replace(tzinfo=None)
        await service._emit_notification("Claude", "old", "normal", expires_at=naive)
        await asyncio.sleep(0.1)

    asyncio.run(scenario())

    assert bus.closed == [42]


def test_replacing_a_notification_postpones_its_expiry() -> None:
    bus = _NotifyBus()

    async def scenario() -> None:
        service = DbusService(_Runtime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        soon = datetime.now(UTC) + timedelta(milliseconds=80)
        later = datetime.now(UTC) + timedelta(hours=1)
        await service._emit_notification("Claude", "a", "normal", key="k", expires_at=soon)
        await service._emit_notification("Claude", "b", "normal", key="k", expires_at=later)
        await asyncio.sleep(0.3)
        service.close()

    asyncio.run(scenario())

    assert bus.closed == []


def test_closing_the_service_cancels_pending_expiries() -> None:
    bus = _NotifyBus()

    async def scenario() -> DbusService:
        service = DbusService(_Runtime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        soon = datetime.now(UTC) + timedelta(milliseconds=80)
        await service._emit_notification("Claude", "a", "normal", expires_at=soon)
        service.close()
        await asyncio.sleep(0.3)
        return service

    asyncio.run(scenario())

    assert bus.closed == []


def test_a_rejected_notification_is_not_tracked() -> None:
    bus = _NotifyBus(reply_type=MessageType.ERROR)

    async def scenario() -> DbusService:
        service = DbusService(_Runtime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        soon = datetime.now(UTC) + timedelta(milliseconds=50)
        await service._emit_notification("Claude", "a", "normal", key="k", expires_at=soon)
        await service._emit_notification("Claude", "b", "normal", key="k")
        await asyncio.sleep(0.2)
        return service

    service = asyncio.run(scenario())

    assert [body[1] for body in bus.notifications] == [0, 0]
    assert bus.closed == []
    assert service._notification_ids == {}


def test_refresh_passes_event_keys_and_expiry_to_the_desktop() -> None:
    expires = datetime.now(UTC) + timedelta(hours=1)
    events = [
        NotificationEvent(title="Claude", message="75%", key="claude:5h", expires_at=expires),
        NotificationEvent(title="Claude", message="91%", key="claude:5h", expires_at=expires),
    ]

    class _EventRuntime(_Runtime):
        def take_notifications(self) -> list[object]:
            return events

    bus = _NotifyBus()

    async def scenario() -> DbusService:
        service = DbusService(_EventRuntime(), bus_factory=lambda: bus)  # type: ignore[arg-type]
        await service.start()
        await service.refresh()
        service.close()
        return service

    asyncio.run(scenario())

    assert [body[1] for body in bus.notifications] == [0, 42]
