from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path
from tomllib import loads

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_NAME = "quotabubble"
LIBRARY_DIR = Path("usr/lib") / PACKAGE_NAME
# System libraries the PyInstaller bundle does not include. The xcb ones are needed by
# Qt's X11 platform plugin, without which the settings app aborts on an X11 session.
DEPENDS = (
    "libegl1",
    "libglib2.0-0",
    "libgl1",
    "libxkbcommon0",
    "libxcb-cursor0",
    "libxcb-icccm4",
    "libxcb-image0",
    "libxcb-keysyms1",
    "libxcb-render-util0",
    "libxcb-shape0",
    "libxcb-util1",
    "libxcb-xkb1",
    "libxkbcommon-x11-0",
)
EXTENSION_DIR = Path("usr/share/gnome-shell/extensions/quotabubble@izzet.dev")
AUTOSTART_FILE = Path("etc/xdg/autostart/dev.izzet.QuotaBubble.EnableExtension.desktop")


def package_version() -> str:
    data = loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]["version"]


def installed_size_kib(root: Path) -> int:
    """Estimate the installed size the way dpkg-gencontrol does: files rounded up to 1 KiB,
    plus 1 KiB for every directory and symlink."""
    return sum(
        (path.stat().st_size + 1023) // 1024 if path.is_file() and not path.is_symlink() else 1
        for path in root.rglob("*")
    )


def control_file(version: str, installed_size: int) -> str:
    return f"""Package: {PACKAGE_NAME}
Version: {version}
Section: utils
Priority: optional
Architecture: amd64
Installed-Size: {installed_size}
Depends: {", ".join(DEPENDS)}
Recommends: gnome-shell
Maintainer: Izzet Yildirim <izzet@izzet.dev>
Description: Desktop AI coding quota monitor for GNOME
 QuotaBubble displays coding-agent usage quotas through a native GNOME Shell extension.
"""


def postinst_script() -> str:
    return """#!/bin/sh
set -e

case "$1" in
    configure)
        if command -v update-desktop-database >/dev/null 2>&1; then
            update-desktop-database -q /usr/share/applications || true
        fi
        if command -v gtk-update-icon-cache >/dev/null 2>&1; then
            gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
        fi
        ;;
esac

exit 0
"""


def postrm_script() -> str:
    return """#!/bin/sh
set -e

case "$1" in
    remove|purge)
        if command -v update-desktop-database >/dev/null 2>&1; then
            update-desktop-database -q /usr/share/applications || true
        fi
        if command -v gtk-update-icon-cache >/dev/null 2>&1; then
            gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
        fi
        ;;
esac

exit 0
"""


def copy_tree(source: Path, destination: Path) -> None:
    shutil.copytree(source, destination, symlinks=True)


def build_package(source: Path, output: Path, version: str) -> None:
    if not source.is_dir():
        raise ValueError(f"missing PyInstaller output: {source}")
    with tempfile.TemporaryDirectory(prefix="quotabubble-deb-") as temporary:
        root = Path(temporary) / PACKAGE_NAME
        library = root / LIBRARY_DIR
        library.parent.mkdir(parents=True)
        copy_tree(source, library)
        enable_extension = library / "enable-extension"
        shutil.copyfile(PROJECT_ROOT / "packaging/linux/enable-extension", enable_extension)
        enable_extension.chmod(0o755)
        autostart = root / AUTOSTART_FILE
        autostart.parent.mkdir(parents=True)
        shutil.copy2(PROJECT_ROOT / "packaging/linux" / AUTOSTART_FILE.name, autostart)

        bin_dir = root / "usr/bin"
        bin_dir.mkdir(parents=True)
        for executable in ("quotabubble-service", "quotabubble-settings"):
            (bin_dir / executable).symlink_to(Path("../lib") / PACKAGE_NAME / executable)

        share = root / "usr/share"
        copy_tree(PROJECT_ROOT / "gnome-shell-extension", root / EXTENSION_DIR)
        (share / "dbus-1/services").mkdir(parents=True)
        (share / "applications").mkdir(parents=True)
        shutil.copy2(
            PROJECT_ROOT / "packaging/linux/dev.izzet.quotabubble.service",
            share / "dbus-1/services/dev.izzet.quotabubble.service",
        )
        shutil.copy2(
            PROJECT_ROOT / "packaging/linux/dev.izzet.QuotaBubbleSettings.desktop",
            share / "applications/dev.izzet.QuotaBubbleSettings.desktop",
        )
        icon = share / "icons/hicolor/scalable/apps/dev.izzet.QuotaBubble.svg"
        icon.parent.mkdir(parents=True)
        shutil.copy2(PROJECT_ROOT / "assets/quotabubble.svg", icon)

        installed_size = installed_size_kib(root)
        debian = root / "DEBIAN"
        debian.mkdir()
        (debian / "control").write_text(control_file(version, installed_size), encoding="utf-8")
        # dpkg only keeps an administrator's changes under /etc for files listed here.
        (debian / "conffiles").write_text(f"/{AUTOSTART_FILE}\n", encoding="utf-8")
        postinst = debian / "postinst"
        postinst.write_text(postinst_script(), encoding="utf-8")
        postinst.chmod(0o755)
        postrm = debian / "postrm"
        postrm.write_text(postrm_script(), encoding="utf-8")
        postrm.chmod(0o755)
        output.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["dpkg-deb", "--root-owner-group", "--build", str(root), str(output)],
            check=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the QuotaBubble Debian package")
    parser.add_argument("--source", type=Path, required=True, help="PyInstaller output directory")
    parser.add_argument("--output", type=Path, required=True, help="Debian package output path")
    parser.add_argument("--version", default=package_version())
    args = parser.parse_args()
    build_package(args.source, args.output, args.version)


if __name__ == "__main__":
    main()
