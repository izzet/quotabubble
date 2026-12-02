from __future__ import annotations

import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path

PACKAGE_ID = "Izzet.QuotaBubble"
ALIAS = "quotabubble"
_ALIAS_RE = re.compile(r"^\s*PortableCommandAlias:", re.MULTILINE)
_EXE_LINE_RE = re.compile(r"^(- RelativeFilePath: QuotaBubble\.exe)(\r?\n)", re.MULTILINE)


def ensure_portable_alias(yaml_text: str, alias: str = ALIAS) -> str:
    """Ensure ``PortableCommandAlias`` is set on the QuotaBubble.exe entry."""
    if _ALIAS_RE.search(yaml_text):
        return yaml_text
    return _EXE_LINE_RE.sub(
        rf"\1\2  PortableCommandAlias: {alias}\2",
        yaml_text,
        count=1,
    )


def submit_update(komac: Path, version: str, url: str, token: str) -> None:
    """Generate winget manifests with komac, enforce the lowercase alias, and submit."""
    with tempfile.TemporaryDirectory(prefix="quotabubble-winget-") as tmp:
        out = Path(tmp)
        subprocess.run(
            [
                str(komac),
                "update",
                PACKAGE_ID,
                "-v",
                version,
                "-u",
                url,
                "-o",
                str(out),
                "--token",
                token,
            ],
            check=True,
        )
        installer = next(out.rglob("*.installer.yaml"))
        updated = ensure_portable_alias(installer.read_text(encoding="utf-8"))
        installer.write_text(updated, encoding="utf-8")
        subprocess.run(
            [str(komac), "submit", str(installer.parent), "--yes", "--token", token],
            check=True,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Update and submit the winget manifest.")
    parser.add_argument("--version", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--komac", type=Path, default=Path("komac.exe"))
    args = parser.parse_args(argv)
    token = os.environ["WINGET_TOKEN"]
    submit_update(args.komac, args.version, args.url, token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
