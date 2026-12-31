from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "scripts"
spec = importlib.util.spec_from_file_location("check_pr_title", SCRIPTS / "check_pr_title.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

title_problem = module.title_problem


@pytest.mark.parametrize(
    "title",
    [
        "feat: remind before a reset expires",
        "fix(ci): stop the winget submit step from hanging",
        "chore(main): release 0.4.0",
        "feat!: drop the old settings file",
        "refactor(ui,app)!: split the settings dialog",
        "Fix: capitalised types count too",
        "  docs: leading whitespace is ignored",
    ],
)
def test_typed_titles_are_rejected(title: str) -> None:
    problem = title_problem(title)

    assert problem is not None
    assert "Leave the type out" in problem
    assert title.strip() in problem


@pytest.mark.parametrize(
    "title",
    [
        "Remind before an available reset expires",
        "Keep types out of pull request titles",
        "Fix the winget step: it hung for three hours",
        "Fixes the notification icon",
        "Feature: not a commit type",
        "Support the feat: syntax in titles",
        "",
    ],
)
def test_plain_titles_are_accepted(title: str) -> None:
    assert title_problem(title) is None


def test_release_please_pull_requests_are_exempt() -> None:
    head = "release-please--branches--main--components--quotabubble"

    assert title_problem("chore(main): release 0.4.0", head) is None
    assert title_problem("chore(main): release 0.4.0", "chore/release-please") is not None


def test_main_reads_the_environment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PR_TITLE", "feat: something")
    monkeypatch.setenv("HEAD_REF", "feat/something")
    assert module.main() == 1
    assert "Leave the type out" in capsys.readouterr().err

    monkeypatch.setenv("PR_TITLE", "Something")
    assert module.main() == 0
    assert capsys.readouterr().err == ""

    monkeypatch.setenv("PR_TITLE", "chore(main): release 1.0.0")
    monkeypatch.setenv("HEAD_REF", "release-please--branches--main")
    assert module.main() == 0


def test_main_without_environment_accepts() -> None:
    # Outside a pull request there is no title to check.
    assert title_problem("") is None
