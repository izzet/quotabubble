from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon, QWidget

from quotabubble.app.notification_policy import NotificationEvent
from quotabubble.ui import icon as icon_module
from quotabubble.ui.icon import app_icon, app_icon_path, toast_icon_path
from quotabubble.ui.tray import TrayIcon


def test_app_icon_includes_a_high_resolution_variant(qapp: object) -> None:
    sizes = {size.width() for size in app_icon().availableSizes()}

    assert 256 in sizes


def test_app_icon_path_writes_ico_once(qapp: object, tmp_path: Path) -> None:
    path = app_icon_path(tmp_path)

    assert path == tmp_path / "app-icon.ico"
    assert path.is_file()
    assert path.read_bytes()[:4] == b"\x00\x00\x01\x00"
    assert app_icon_path(tmp_path) == path


def test_toast_icon_is_a_light_tile_while_the_app_icon_stays_dark(qapp: object) -> None:
    # Windows inverts a dark notification icon, so toasts use a light tile instead.
    dark = icon_module._pixmap(64, icon_module.APP_PALETTE).toImage().pixelColor(8, 32)
    light = icon_module._pixmap(64, icon_module.TOAST_PALETTE).toImage().pixelColor(8, 32)

    assert dark.lightness() < 60
    assert light.lightness() > 200


def test_toast_icon_path_is_a_separate_file_that_stays_current(
    qapp: object, tmp_path: Path
) -> None:
    path = toast_icon_path(tmp_path)
    ico_header = bytes([0, 0, 1, 0])

    assert path == tmp_path / "toast-icon.ico"
    assert path != app_icon_path(tmp_path)
    assert path.read_bytes()[:4] == ico_header

    path.write_bytes(b"stale")
    assert toast_icon_path(tmp_path).read_bytes()[:4] == ico_header


def test_tray_show_notification_uses_app_icon_for_info(qapp: object, monkeypatch: object) -> None:
    import quotabubble.ui.tray as tray_module

    monkeypatch.setattr(tray_module, "platform_show_notification", lambda *_a, **_k: False)
    tray = TrayIcon(QWidget())
    calls: list[tuple[str, str, object, int]] = []
    monkeypatch.setattr(tray, "showMessage", lambda *args: calls.append(args))

    info, warning = QSystemTrayIcon.MessageIcon.Information, QSystemTrayIcon.MessageIcon.Warning
    tray.show_notification("QuotaBubble", "hello", info, timeout_ms=5000)
    tray.show_notification("QuotaBubble", "warn", warning, timeout_ms=5000)

    assert isinstance(calls[0][2], QIcon)
    assert calls[1][2] == QSystemTrayIcon.MessageIcon.Warning


def test_tray_show_notification_uses_platform_toast_when_handled(
    qapp: object, monkeypatch: object, tmp_path: Path
) -> None:
    import quotabubble.ui.tray as tray_module

    sent: list[tuple[str, str, object, object, object]] = []
    monkeypatch.setattr(tray_module, "app_icon_path", lambda: tmp_path / "app-icon.png")
    monkeypatch.setattr(
        tray_module,
        "platform_show_notification",
        lambda title, msg, icon, key=None, expires_at=None: (
            sent.append((title, msg, icon, key, expires_at)) or True
        ),
    )
    tray = TrayIcon(QWidget())
    monkeypatch.setattr(
        tray, "showMessage", lambda *_a: (_ for _ in ()).throw(AssertionError("unexpected"))
    )

    tray.show_notification("QuotaBubble", "hello")
    expiry = datetime(2026, 12, 20, tzinfo=UTC)
    event = NotificationEvent(title="QuotaBubble", message="hi", key="claude:5h", expires_at=expiry)
    tray.show_notification("QuotaBubble", "hi", event=event)

    icon = tmp_path / "app-icon.png"
    assert sent == [
        ("QuotaBubble", "hello", icon, None, None),
        ("QuotaBubble", "hi", icon, "claude:5h", expiry),
    ]
