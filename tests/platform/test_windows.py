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


def test_configure_app_identity_sets_aumid_and_registry_when_unpackaged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    from pathlib import Path

    from quotabubble.platform import windows

    aumids: list[str] = []
    written: list[tuple[str, str]] = []

    class _FakeShell32:
        def SetCurrentProcessExplicitAppUserModelID(self, value: str) -> int:
            aumids.append(value)
            return 0

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    monkeypatch.setattr(windows, "_shell32", _FakeShell32())
    monkeypatch.setattr(windows.winreg, "CreateKey", lambda *args: _FakeKey())
    monkeypatch.setattr(
        windows.winreg, "SetValueEx", lambda key, name, _r, _t, value: written.append((name, value))
    )

    icon = Path(str(tmp_path)) / "app-icon.png"
    windows.configure_app_identity(icon)

    assert aumids == [windows.AUMID]
    assert written == [("DisplayName", "QuotaBubble"), ("IconUri", str(icon))]


def test_configure_app_identity_skips_when_packaged(monkeypatch: pytest.MonkeyPatch) -> None:
    from quotabubble.platform import windows

    def fail(*args: object) -> None:
        raise AssertionError("a packaged app must not register an unpackaged AUMID")

    monkeypatch.setattr(windows, "is_packaged", lambda: True)
    monkeypatch.setattr(windows.winreg, "CreateKey", fail)

    windows.configure_app_identity()


def test_show_notification_launches_winrt_toast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from base64 import b64decode

    from quotabubble.platform import windows

    launched: list[list[str]] = []

    class _ImmediateThread:
        def __init__(self, *, target: object, daemon: bool = False) -> None:
            self._target = target

        def start(self) -> None:
            self._target()

    monkeypatch.setattr(windows, "is_packaged", lambda: False)
    monkeypatch.setattr(windows.threading, "Thread", _ImmediateThread)
    monkeypatch.setattr(windows.subprocess, "run", lambda cmd, **_kw: launched.append(cmd))

    assert windows.show_notification("QuotaBubble", "5h & 'weekly' <ok>") is True
    assert len(launched) == 1
    script = b64decode(launched[0][-1]).decode("utf-16le")
    assert "CreateToastNotifier('izzet.quotabubble')" in script
    assert "&lt;ok&gt;" in script


def test_show_notification_returns_false_on_thread_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from quotabubble.platform import windows

    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("cannot start thread")

    monkeypatch.setattr(windows, "is_packaged", lambda: True)
    monkeypatch.setattr(windows.threading, "Thread", fail)

    assert windows.show_notification("QuotaBubble", "hello") is False
