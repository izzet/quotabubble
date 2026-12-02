from __future__ import annotations

import argparse
import io
import os
import subprocess
import tempfile
from pathlib import Path

from ruamel.yaml import YAML

PACKAGE_ID = "Izzet.QuotaBubble"
EXE_NAME = "QuotaBubble.exe"
ALIAS = "quotabubble"


def ensure_portable_alias(yaml_text: str, alias: str = ALIAS) -> str:
    """Ensure ``PortableCommandAlias`` is set on the QuotaBubble.exe entry."""
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    data = yaml.load(yaml_text)
    for entry in data.get("NestedInstallerFiles") or []:
        if isinstance(entry, dict) and entry.get("RelativeFilePath") == EXE_NAME:
            entry.setdefault("PortableCommandAlias", alias)
    buf = io.StringIO()
    yaml.dump(data, buf)
    return buf.getvalue()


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
