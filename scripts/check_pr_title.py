"""Fail a pull request whose title starts with a Conventional Commit type.

GitHub copies the pull request title into the merge commit's message, and
release-please reads a typed title there as a second commit, so the change would
be listed twice in the changelog. Commit messages keep their types; the title
does not.

Reads the title from PR_TITLE and the source branch from HEAD_REF, as set by the
pull request workflow.
"""

from __future__ import annotations

import os
import re
import sys

TYPES = (
    "feat",
    "fix",
    "perf",
    "docs",
    "style",
    "refactor",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
)
TYPED_TITLE = re.compile(rf"^(?:{'|'.join(TYPES)})(?:\([^)]*\))?!?:\s", re.IGNORECASE)
# release-please titles its own release pull request, e.g. "chore(main): release 0.4.0".
RELEASE_BRANCH_PREFIX = "release-please--"


def title_problem(title: str, head_ref: str = "") -> str | None:
    """Why the title is not allowed, or None when it is."""
    if head_ref.startswith(RELEASE_BRANCH_PREFIX):
        return None
    if TYPED_TITLE.match(title.strip()):
        return (
            f"The pull request title starts with a commit type: {title!r}.\n"
            "Leave the type out, for example 'Remind before an available reset expires' "
            "instead of 'feat: remind before an available reset expires'. The commits "
            "inside the pull request keep their types. GitHub copies the title into the "
            "merge commit, and a typed title would list the change in the changelog twice.\n"
            "Edit the title on GitHub; this check runs again."
        )
    return None


def main() -> int:
    problem = title_problem(os.environ.get("PR_TITLE", ""), os.environ.get("HEAD_REF", ""))
    if problem is None:
        return 0
    print(problem, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
