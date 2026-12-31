"""Rebuild the marketing images and video: all of them, or just the ones named."""

from __future__ import annotations

import argparse

import make_demo
import make_screenshots
import make_social
import make_store_screenshots
from PySide6.QtWidgets import QApplication

TARGETS = {
    "screenshots": make_screenshots.build,
    "social": make_social.build,
    "store": make_store_screenshots.build,
    "demo": make_demo.build,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="*", help=f"any of: {', '.join(TARGETS)} (default: all)")
    args = parser.parse_args()
    unknown = [name for name in args.targets if name not in TARGETS]
    if unknown:
        parser.error(f"unknown target: {', '.join(unknown)}")
    QApplication.instance() or QApplication([])
    for name in args.targets or TARGETS:
        TARGETS[name]()


if __name__ == "__main__":
    main()
