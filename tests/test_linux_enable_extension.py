from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PACKAGING = Path(__file__).parents[1] / "packaging/linux"
SCRIPT = PACKAGING / "enable-extension"
AUTOSTART = PACKAGING / "dev.izzet.QuotaBubble.EnableExtension.desktop"
UUID = "quotabubble@izzet.dev"

pytestmark = pytest.mark.skipif(
    sys.platform != "linux",
    reason="The extension is Linux only",
)


class Desktop:
    """Runs the script against stand-ins for the GNOME command-line tools."""

    def __init__(self, root: Path) -> None:
        self.bin = root / "bin"
        self.bin.mkdir()
        self.calls = root / "calls"
        self.marker = root / "state/quotabubble/extension-enabled-once"
        self.env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(root),
            "XDG_STATE_HOME": str(root / "state"),
        }
        self.tool("sleep", "exit 0")
        self.disabled_extensions("@as []")
        self.failing_attempts(0)

    def tool(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def disabled_extensions(self, value: str) -> None:
        self.tool("gsettings", f'echo "{value}"')

    def failing_attempts(self, count: int) -> None:
        self.tool(
            "gnome-extensions",
            f'echo "$@" >> "{self.calls}"\n[ "$(wc -l < "{self.calls}")" -gt {count} ]',
        )

    def login(self) -> list[str]:
        self.calls.unlink(missing_ok=True)
        subprocess.run(["/bin/sh", str(SCRIPT)], env=self.env, check=True, timeout=30)
        return self.calls.read_text(encoding="utf-8").splitlines() if self.calls.exists() else []


@pytest.fixture
def desktop(tmp_path: Path) -> Desktop:
    return Desktop(tmp_path)


def test_first_login_enables_the_extension_and_later_logins_do_not(desktop: Desktop) -> None:
    assert desktop.login() == [f"enable {UUID}"]
    assert desktop.marker.exists()
    assert desktop.login() == []


def test_an_extension_the_user_turned_off_stays_off(desktop: Desktop) -> None:
    desktop.disabled_extensions(f"['other@example.com', '{UUID}']")

    assert desktop.login() == []

    desktop.disabled_extensions("@as []")
    assert desktop.login() == []


def test_waits_for_gnome_shell_to_start(desktop: Desktop) -> None:
    desktop.failing_attempts(3)

    assert len(desktop.login()) == 4
    assert desktop.marker.exists()


def test_tries_again_at_the_next_login_when_the_shell_never_answers(desktop: Desktop) -> None:
    desktop.failing_attempts(100)
    assert len(desktop.login()) == 10
    assert not desktop.marker.exists()

    desktop.failing_attempts(0)
    assert desktop.login() == [f"enable {UUID}"]


def test_autostart_entry_runs_the_installed_script_on_gnome_only() -> None:
    entry = AUTOSTART.read_text(encoding="utf-8").splitlines()

    assert "Exec=/usr/lib/quotabubble/enable-extension" in entry
    # The entry stays behind as a conffile after `apt remove`; TryExec makes it inert.
    assert "TryExec=/usr/lib/quotabubble/enable-extension" in entry
    assert "OnlyShowIn=GNOME;" in entry
