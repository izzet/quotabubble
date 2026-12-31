# ruff: noqa: F821, UP037

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime

from dbus_fast import Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, method, signal

from quotabubble.service.runtime import ServiceRuntime

BUS_NAME = "dev.izzet.quotabubble"
OBJECT_PATH = "/dev/izzet/quotabubble"
INTERFACE_NAME = "dev.izzet.quotabubble.Service1"
NOTIFICATIONS_BUS_NAME = "org.freedesktop.Notifications"
NOTIFICATIONS_PATH = "/org/freedesktop/Notifications"


class QuotaBubbleInterface(ServiceInterface):
    def __init__(self, service: "DbusService") -> None:
        super().__init__(INTERFACE_NAME)
        self._service = service

    @method()
    def GetState(self) -> "s":
        return self._service.runtime.state_json()

    @method()
    def Refresh(self):
        self._service.request_refresh()

    @method()
    def SetPosition(self, x: "i", y: "i"):
        self._service.set_position(x, y)

    @method()
    def ReloadSettings(self):
        self._service.request_settings_reload()

    @method()
    def TestNotification(self):
        self._service.send_test_notification()

    @signal()
    def StateChanged(self, state: "s") -> "s":
        return state

    @signal()
    def NotificationRaised(self, title: "s", message: "s", urgency: "s") -> "sss":
        return [title, message, urgency]

    @signal()
    def AppearanceChanged(self, appearance: "s") -> "s":
        return appearance


class DbusService:
    def __init__(
        self,
        runtime: ServiceRuntime,
        *,
        bus_factory: Callable[[], MessageBus] = MessageBus,
    ) -> None:
        self.runtime = runtime
        self._bus_factory = bus_factory
        self._bus: MessageBus | None = None
        self._interface = QuotaBubbleInterface(self)
        self._refresh_task: asyncio.Task[None] | None = None
        # Desktop notification ids by event key, so a new event with the same key replaces
        # the earlier notification instead of stacking beside it.
        self._notification_ids: dict[str, int] = {}
        self._close_timers: dict[int, asyncio.TimerHandle] = {}
        self._close_tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        self._bus = await self._bus_factory().connect()
        self._bus.export(OBJECT_PATH, self._interface)
        await self._bus.request_name(BUS_NAME)

    async def run(self) -> None:
        try:
            await self.start()
            await self.refresh()
            while True:
                await asyncio.sleep(self.runtime.refresh_interval_seconds)
                await self.refresh()
        finally:
            self.close()

    def close(self) -> None:
        for timer in self._close_timers.values():
            timer.cancel()
        self._close_timers.clear()
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None

    def request_refresh(self) -> None:
        if self._refresh_task is None or self._refresh_task.done():
            self._refresh_task = asyncio.create_task(self.refresh())

    def set_position(self, x: int, y: int) -> None:
        self.runtime.set_position(x, y)

    def request_settings_reload(self) -> None:
        if self._refresh_task is None or self._refresh_task.done():
            self._refresh_task = asyncio.create_task(self.reload_settings())

    def send_test_notification(self) -> None:
        asyncio.create_task(
            self._emit_notification(
                "QuotaBubble",
                "Test notification: QuotaBubble alerts are configured properly.",
                "normal",
            )
        )

    async def refresh(self) -> None:
        await asyncio.to_thread(self.runtime.refresh, force=True)
        self._interface.StateChanged(self.runtime.state_json())
        for event in self.runtime.take_notifications():
            await self._emit_notification(
                event.title,
                event.message,
                event.urgency,
                key=event.key,
                expires_at=event.expires_at,
            )

    async def _emit_notification(
        self,
        title: str,
        message: str,
        urgency: str,
        *,
        key: str | None = None,
        expires_at: datetime | None = None,
    ) -> None:
        self._interface.NotificationRaised(title, message, urgency)
        if self._bus is None:
            return
        replaces_id = self._notification_ids.get(key, 0) if key else 0
        reply = await self._bus.call(
            Message(
                destination=NOTIFICATIONS_BUS_NAME,
                path=NOTIFICATIONS_PATH,
                interface=NOTIFICATIONS_BUS_NAME,
                member="Notify",
                signature="susssasa{sv}i",
                body=[
                    "QuotaBubble",
                    replaces_id,
                    "",
                    title,
                    message,
                    [],
                    {"urgency": Variant("y", 2 if urgency == "critical" else 1)},
                    -1,
                ],
            )
        )
        notification_id = _notification_id(reply)
        if notification_id is None:
            return
        if key:
            self._notification_ids[key] = notification_id
        self._schedule_close(notification_id, expires_at)

    def _schedule_close(self, notification_id: int, expires_at: datetime | None) -> None:
        """Remove the notification from the shade once it stops being useful."""
        previous = self._close_timers.pop(notification_id, None)
        if previous is not None:
            previous.cancel()
        if expires_at is None:
            return
        delay = max(0.0, (_aware(expires_at) - datetime.now(UTC)).total_seconds())
        self._close_timers[notification_id] = asyncio.get_running_loop().call_later(
            delay, self._start_close, notification_id
        )

    def _start_close(self, notification_id: int) -> None:
        self._close_timers.pop(notification_id, None)
        task = asyncio.create_task(self._close_notification(notification_id))
        self._close_tasks.add(task)
        task.add_done_callback(self._close_tasks.discard)

    async def _close_notification(self, notification_id: int) -> None:
        for key, known_id in list(self._notification_ids.items()):
            if known_id == notification_id:
                del self._notification_ids[key]
        if self._bus is None:
            return
        await self._bus.call(
            Message(
                destination=NOTIFICATIONS_BUS_NAME,
                path=NOTIFICATIONS_PATH,
                interface=NOTIFICATIONS_BUS_NAME,
                member="CloseNotification",
                signature="u",
                body=[notification_id],
            )
        )

    async def reload_settings(self) -> None:
        await asyncio.to_thread(self.runtime.reload_settings)
        self._interface.AppearanceChanged(self.runtime.appearance_json())
        await self.refresh()


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _notification_id(reply: Message | None) -> int | None:
    """The id the notification server gave the notification, if it accepted it."""
    if reply is None or reply.message_type is not MessageType.METHOD_RETURN or not reply.body:
        return None
    notification_id = reply.body[0]
    return notification_id if isinstance(notification_id, int) and notification_id > 0 else None

