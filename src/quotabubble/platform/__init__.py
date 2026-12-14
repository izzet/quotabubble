from __future__ import annotations

import sys

if sys.platform == "win32":
    from quotabubble.platform.windows import (
        configure_app_identity,
        configure_window,
        is_packaged,
        set_launch_at_login,
        show_notification,
    )
else:
    if sys.platform == "darwin":
        from quotabubble.platform.macos import configure_window, set_launch_at_login
    else:
        from quotabubble.platform.linux import configure_window, set_launch_at_login

    def configure_app_identity(icon_path: object = None) -> None:
        return None

    def show_notification(
        title: str,
        message: str,
        icon_path: object = None,
        *,
        key: str | None = None,
        expires_at: object = None,
    ) -> bool:
        return False

    def is_packaged() -> bool:
        return False


__all__ = [
    "configure_app_identity",
    "configure_window",
    "is_packaged",
    "set_launch_at_login",
    "show_notification",
]
