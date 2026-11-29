from __future__ import annotations

import ctypes
import html
import subprocess
import threading
import winreg
from base64 import b64encode
from ctypes import wintypes
from pathlib import Path

from PySide6.QtWidgets import QWidget

from quotabubble.platform.launch import launch_command

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUMID = "izzet.quotabubble"
AUMID_KEY = rf"Software\Classes\AppUserModelId\{AUMID}"
APP_NAME = "QuotaBubble"
APPMODEL_ERROR_NO_PACKAGE = 15700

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
    _shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, AUMID_KEY) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        if icon_path is not None:
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(icon_path))


def show_notification(
    title: str, message: str, icon_path: Path | None = None
) -> bool:
    """Send a native Windows WinRT toast notification using the app's AUMID."""
    toast_xml = (
        '<toast><visual><binding template="ToastGeneric">'
        f"<text>{html.escape(title)}</text><text>{html.escape(message)}</text>"
        "</binding></visual></toast>"
    )
    notifier = (
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier()"
        if is_packaged()
        else f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{AUMID}')"
    )
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
        "ContentType = WindowsRuntime] | Out-Null\n"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, "
        "ContentType = WindowsRuntime] | Out-Null\n"
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument\n"
        f"$xml.LoadXml('{toast_xml.replace(chr(39), chr(39) * 2)}')\n"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)\n"
        f"{notifier}.Show($toast)"
    )
    encoded = b64encode(ps.encode("utf-16le")).decode("ascii")
    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]

    def _run() -> None:
        subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    try:
        threading.Thread(target=_run, daemon=True).start()
    except RuntimeError:
        return False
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
