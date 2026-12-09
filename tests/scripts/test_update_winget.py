from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "scripts"
spec = importlib.util.spec_from_file_location("update_winget", SCRIPTS / "update_winget.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

ensure_portable_alias = module.ensure_portable_alias
submit_update = module.submit_update
KOMAC_TIMEOUT_SECONDS = module.KOMAC_TIMEOUT_SECONDS

SAMPLE_INSTALLER = (
    "# yaml-language-server: $schema=https://aka.ms/winget-manifest.installer.1.28.0.schema.json\n"
    "PackageIdentifier: Izzet.QuotaBubble\n"
    "NestedInstallerType: portable\n"
    "NestedInstallerFiles:\n"
    "- RelativeFilePath: QuotaBubble.exe\n"
    "ReleaseDate: 2026-12-01\n"
)


def test_ensure_portable_alias_inserts_lowercase_alias_and_preserves_comments() -> None:
    updated = ensure_portable_alias(SAMPLE_INSTALLER)

    assert updated.startswith("# yaml-language-server:")
    assert (
        "- RelativeFilePath: QuotaBubble.exe\n"
        "  PortableCommandAlias: quotabubble\n"
        "ReleaseDate: 2026-12-01\n"
    ) in updated


def test_ensure_portable_alias_is_idempotent() -> None:
    already = SAMPLE_INSTALLER.replace(
        "- RelativeFilePath: QuotaBubble.exe\n",
        "- RelativeFilePath: QuotaBubble.exe\n  PortableCommandAlias: quotabubble\n",
    )

    assert ensure_portable_alias(already) == already


def test_submit_update_patches_manifest_before_submitting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    commands: list[list[str]] = []

    def fake_run(
        cmd: list[str], *, check: bool = False, **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        assert check is True
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["timeout"] == KOMAC_TIMEOUT_SECONDS
        commands.append(cmd)
        if cmd[1] == "update":
            assert "--exit" in cmd
            out = Path(cmd[cmd.index("-o") + 1]) / "0.3.2"
            out.mkdir(parents=True)
            (out / "Izzet.QuotaBubble.installer.yaml").write_text(
                SAMPLE_INSTALLER, encoding="utf-8"
            )
        elif cmd[1] == "submit":
            installer = Path(cmd[2]) / "Izzet.QuotaBubble.installer.yaml"
            assert "PortableCommandAlias: quotabubble" in installer.read_text(encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    submit_update(tmp_path / "komac.exe", "0.3.2", "https://example.com/qb.zip", "tok")

    assert [cmd[1] for cmd in commands] == ["update", "submit"]
