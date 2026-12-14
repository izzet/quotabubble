from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")

APPMODEL_ERROR_NO_PACKAGE = 15700
ERROR_INSUFFICIENT_BUFFER = 122


class _FakeKernel32:
    def __init__(self, result: int) -> None:
        self._result = result

        class _Call:
            def __call__(inner, length, buffer) -> int:
                return self._result

        self.GetCurrentPackageFullName = _Call()


def test_an_unpackaged_process_is_not_packaged() -> None:
    from quotabubble.platform import windows

    assert windows.is_packaged() is False


@pytest.mark.parametrize(
    ("result", "expected"),
    [(APPMODEL_ERROR_NO_PACKAGE, False), (ERROR_INSUFFICIENT_BUFFER, True), (0, True)],
)
def test_packaged_means_the_process_has_package_identity(
    monkeypatch: pytest.MonkeyPatch, result: int, expected: bool
) -> None:
    from quotabubble.platform import windows

    monkeypatch.setattr(windows, "_kernel32", _FakeKernel32(result))

    assert windows.is_packaged() is expected


class _FakeKey:
    def __enter__(self) -> _FakeKey:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def test_launch_at_login_writes_the_run_key_when_unpackaged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quotabubble.platform import windows

    written: list[tuple[str, str]] = []
    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    monkeypatch.setattr(windows, "launch_command", lambda: "quotabubble.exe")
    monkeypatch.setattr(windows.winreg, "OpenKey", lambda *args: _FakeKey())
    monkeypatch.setattr(
        windows.winreg, "SetValueEx", lambda key, name, _r, _t, value: written.append((name, value))
    )

    windows.set_launch_at_login(True)

    assert written == [("QuotaBubble", "quotabubble.exe")]


def test_launch_at_login_removes_the_run_key_and_tolerates_a_missing_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quotabubble.platform import windows

    deleted: list[str] = []

    def delete(key: object, name: str) -> None:
        deleted.append(name)
        raise FileNotFoundError

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    monkeypatch.setattr(windows.winreg, "OpenKey", lambda *args: _FakeKey())
    monkeypatch.setattr(windows.winreg, "DeleteValue", delete)

    windows.set_launch_at_login(False)

    assert deleted == ["QuotaBubble"]


@pytest.mark.parametrize("enabled", [True, False])
def test_launch_at_login_does_not_touch_the_registry_when_packaged(
    monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    from quotabubble.platform import windows

    def fail(*args: object) -> None:
        raise AssertionError("a packaged app must not write the Run key")

    monkeypatch.setattr(windows, "is_packaged", lambda: True)
    monkeypatch.setattr(windows.winreg, "OpenKey", fail)

    windows.set_launch_at_login(enabled)


def test_configure_app_identity_sets_aumid_and_registers_hkey_when_unpackaged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    from pathlib import Path
    from types import SimpleNamespace

    from quotabubble.platform import windows

    aumids: list[str] = []
    registered: list[tuple[str, str, object]] = []

    class _FakeShell32:
        def SetCurrentProcessExplicitAppUserModelID(self, value: str) -> int:
            aumids.append(value)
            return 0

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    monkeypatch.setattr(windows, "_shell32", _FakeShell32())
    monkeypatch.setitem(
        sys.modules,
        "windows_toasts.register_hkey_aumid",
        SimpleNamespace(
            register_hkey=lambda app_id, app_name, icon_path=None: registered.append(
                (app_id, app_name, icon_path)
            )
        ),
    )

    icon = Path(str(tmp_path)) / "app-icon.ico"
    windows.configure_app_identity(icon)

    assert aumids == [windows.AUMID]
    assert registered == [(windows.AUMID, "QuotaBubble", icon)]


def test_configure_app_identity_removes_the_legacy_registration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from quotabubble.platform import windows

    deleted: list[str] = []
    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    monkeypatch.setattr(
        windows,
        "_shell32",
        SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=lambda value: 0),
    )
    monkeypatch.setitem(
        sys.modules,
        "windows_toasts.register_hkey_aumid",
        SimpleNamespace(register_hkey=lambda *args, **kwargs: None),
    )
    monkeypatch.setattr(windows.winreg, "DeleteKey", lambda _root, key: deleted.append(key))

    windows.configure_app_identity()

    assert windows.AUMID not in windows.LEGACY_AUMIDS
    expected = [windows.AUMID_KEYS_ROOT + chr(92) + legacy for legacy in windows.LEGACY_AUMIDS]
    assert deleted == expected


def test_configure_app_identity_ignores_a_missing_legacy_registration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from quotabubble.platform import windows

    def missing(_root: object, _key: str) -> None:
        raise FileNotFoundError

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    monkeypatch.setattr(
        windows,
        "_shell32",
        SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=lambda value: 0),
    )
    monkeypatch.setitem(
        sys.modules,
        "windows_toasts.register_hkey_aumid",
        SimpleNamespace(register_hkey=lambda *args, **kwargs: None),
    )
    monkeypatch.setattr(windows.winreg, "DeleteKey", missing)

    windows.configure_app_identity()


def test_configure_app_identity_skips_when_packaged(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from quotabubble.platform import windows

    def fail(*args: object) -> None:
        raise AssertionError("a packaged app must not register an unpackaged AUMID")

    monkeypatch.setattr(windows, "is_packaged", lambda: True)
    monkeypatch.setitem(
        sys.modules,
        "windows_toasts.register_hkey_aumid",
        SimpleNamespace(register_hkey=fail),
    )

    windows.configure_app_identity()


class _FakeWinrt:
    """Stands in for the winrt modules and records what would be shown."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from types import SimpleNamespace

        self.shown: list[_FakeWinrt.Toast] = []
        self.aumids: list[str] = []
        outer = self

        class XmlDocument:
            def load_xml(self, xml: str) -> None:
                self.xml = xml

        class Toast:
            def __init__(self, document: XmlDocument) -> None:
                self.document = document
                self.expiration_time = None

        class Notifier:
            def show(self, toast: Toast) -> None:
                outer.shown.append(toast)

        def create_toast_notifier(aumid: str) -> Notifier:
            outer.aumids.append(aumid)
            return Notifier()

        self.Toast = Toast
        monkeypatch.setitem(
            sys.modules, "winrt.windows.data.xml.dom", SimpleNamespace(XmlDocument=XmlDocument)
        )
        monkeypatch.setitem(
            sys.modules,
            "winrt.windows.ui.notifications",
            SimpleNamespace(
                ToastNotification=Toast,
                ToastNotificationManager=SimpleNamespace(
                    create_toast_notifier=create_toast_notifier
                ),
            ),
        )


def test_show_notification_sends_toast_with_its_text_in_the_xml(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quotabubble.platform import windows

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    fake = _FakeWinrt(monkeypatch)

    assert windows.show_notification("QuotaBubble", "5h: 80% used") is True

    assert fake.aumids == [windows.AUMID]
    (toast,) = fake.shown
    assert "<text>QuotaBubble</text><text>5h: 80% used</text>" in toast.document.xml
    assert "{text1}" not in toast.document.xml
    assert toast.group == windows.NOTIFICATION_GROUP
    assert toast.tag  # a fresh tag, so unrelated notifications never replace each other
    assert toast.expiration_time is None


def test_show_notification_with_a_key_replaces_the_previous_toast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime, timedelta

    from quotabubble.platform import windows

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    fake = _FakeWinrt(monkeypatch)
    expires = datetime.now(UTC) + timedelta(hours=5)

    windows.show_notification("QuotaBubble", "75% used", key="claude:5h", expires_at=expires)
    windows.show_notification("QuotaBubble", "91% used", key="claude:5h", expires_at=expires)
    windows.show_notification("QuotaBubble", "other", key="codex:5h")

    first, second, other = fake.shown
    assert (first.tag, first.group) == (second.tag, second.group)
    assert other.tag != first.tag
    assert first.tag == "claude:5h"
    assert first.expiration_time == expires


def test_show_notification_truncates_long_keys_to_a_usable_tag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quotabubble.platform import windows

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    fake = _FakeWinrt(monkeypatch)

    windows.show_notification("QuotaBubble", "x", key="k" * 200)

    assert len(fake.shown[0].tag) == windows.MAX_TOAST_TAG_LENGTH


def test_toast_xml_escapes_the_text() -> None:
    from quotabubble.platform import windows

    xml = windows.toast_xml("A & B", "<5h> used")

    assert "<text>A &amp; B</text><text>&lt;5h&gt; used</text>" in xml


def test_toast_expiration_is_capped_and_ignores_the_past() -> None:
    from datetime import UTC, datetime, timedelta

    from quotabubble.platform import windows

    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)

    assert windows.toast_expiration(None, now) is None
    assert windows.toast_expiration(now + timedelta(hours=5), now) == now + timedelta(hours=5)
    assert windows.toast_expiration(now + timedelta(days=6), now) == now + timedelta(days=3)
    assert windows.toast_expiration(now - timedelta(minutes=1), now) is None
    naive = (now + timedelta(hours=1)).replace(tzinfo=None)
    assert windows.toast_expiration(naive, now) == now + timedelta(hours=1)


def test_show_notification_skips_when_packaged(monkeypatch: pytest.MonkeyPatch) -> None:
    from quotabubble.platform import windows

    monkeypatch.setattr(windows, "is_packaged", lambda: True)

    assert windows.show_notification("QuotaBubble", "hello") is False
