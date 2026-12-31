from __future__ import annotations

import ctypes
import uuid
import winreg
from ctypes import wintypes
from datetime import UTC, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from PySide6.QtWidgets import QWidget

from quotabubble.platform.launch import launch_command

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Windows caches the notification icon per AppUserModelID and never re-reads it, so changing the
# icon means a new ID. The previous ID is removed on startup.
AUMID = "izzet.quotabubble.app"
LEGACY_AUMIDS = ("izzet.quotabubble",)
AUMID_KEYS_ROOT = r"Software\Classes\AppUserModelId"
AUMID_KEY = rf"{AUMID_KEYS_ROOT}\{AUMID}"
APP_NAME = "QuotaBubble"
APPMODEL_ERROR_NO_PACKAGE = 15700
NOTIFICATION_GROUP = "quotabubble"
# Windows accepts tags of up to 64 characters but cannot read a 64 character one back.
MAX_TOAST_TAG_LENGTH = 63
# Windows removes a toast from the notification center after at most three days.
MAX_TOAST_LIFETIME = timedelta(days=3)

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32
_shell32 = ctypes.windll.shell32

if ctypes.sizeof(ctypes.c_void_p) == 8:
    _get_window_long = _user32.GetWindowLongPtrW
    _set_window_long = _user32.SetWindowLongPtrW
else:
    _get_window_long = _user32.GetWindowLongW
    _set_window_long = _user32.SetWindowLongW

_get_window_long.argtypes = [wintypes.HWND, ctypes.c_int]
_get_window_long.restype = ctypes.c_ssize_t
_set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_set_window_long.restype = ctypes.c_ssize_t
_kernel32.GetCurrentPackageFullName.argtypes = [
    ctypes.POINTER(wintypes.UINT),
    wintypes.LPWSTR,
]
_kernel32.GetCurrentPackageFullName.restype = ctypes.c_long
_shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [wintypes.LPCWSTR]
_shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long


def is_packaged() -> bool:
    """Whether the app runs from an MSIX package (e.g. the Microsoft Store build)."""
    length = wintypes.UINT(0)
    result = _kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
    return result != APPMODEL_ERROR_NO_PACKAGE


def configure_app_identity(icon_path: Path | None = None) -> None:
    """Register an explicit AUMID so Windows toasts show QuotaBubble instead of Python."""
    if is_packaged():
        return
    from windows_toasts.register_hkey_aumid import register_hkey

    _shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    register_hkey(AUMID, APP_NAME, icon_path)
    _remove_legacy_identities()


def _remove_legacy_identities() -> None:
    """Drop the registrations of earlier app identities so Windows lists the app once."""
    for legacy in LEGACY_AUMIDS:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{AUMID_KEYS_ROOT}\{legacy}")
        except OSError:
            pass  # never registered, or already removed


def toast_xml(title: str, message: str) -> str:
    """Toast XML with the text written into it.

    The text is deliberately not data-bound. windows-toasts sends it as ``{text1}``
    placeholders plus a separate data payload, and Windows drops that payload after about
    a day, after which the toast can no longer show its text in the notification center.
    """
    return (
        '<toast><visual><binding template="ToastGeneric">'
        f"<text>{escape(title)}</text><text>{escape(message)}</text>"
        "</binding></visual></toast>"
    )


def toast_expiration(expires_at: datetime | None, now: datetime | None = None) -> datetime | None:
    """When Windows should drop the toast, or None to keep its default (three days)."""
    if expires_at is None:
        return None
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    now = now or datetime.now(UTC)
    expiry = min(expires_at, now + MAX_TOAST_LIFETIME)
    return expiry if expiry > now else None


def show_notification(
    title: str,
    message: str,
    icon_path: Path | None = None,
    *,
    key: str | None = None,
    expires_at: datetime | None = None,
) -> bool:
    """Send a native Windows toast using the app AUMID.

    Toasts with the same ``key`` replace one another in the notification center, and a
    toast is removed once ``expires_at`` passes.
    """
    if is_packaged():
        return False
    from winrt.windows.data.xml.dom import XmlDocument
    from winrt.windows.ui.notifications import ToastNotification, ToastNotificationManager

    document = XmlDocument()
    document.load_xml(toast_xml(title, message))
    toast = ToastNotification(document)
    toast.tag = (key or uuid.uuid4().hex)[:MAX_TOAST_TAG_LENGTH]
    toast.group = NOTIFICATION_GROUP
    expiration = toast_expiration(expires_at)
    if expiration is not None:
        toast.expiration_time = expiration
    ToastNotificationManager.create_toast_notifier(AUMID).show(toast)
    return True


def configure_window(widget: QWidget) -> None:
    hwnd = wintypes.HWND(int(widget.winId()))
    style = _get_window_long(hwnd, GWL_EXSTYLE)
    style |= WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    style &= ~WS_EX_APPWINDOW
    _set_window_long(hwnd, GWL_EXSTYLE, style)


def set_launch_at_login(enabled: bool) -> None:
    # A packaged app's registry writes are redirected to a private hive that
    # Windows never reads at sign-in; its startup task is toggled by the user
    # in Windows Settings instead.
    if is_packaged():
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
