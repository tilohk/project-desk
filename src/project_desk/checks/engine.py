"""Runs the rules on one version of a set."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from project_desk.als import LiveSetSnapshot
from project_desk.checks.issues import SEVERITY_ORDER, Issue
from project_desk.checks.rules import RULES


def _is_file(path: str) -> bool:
    # is_file() returns False for unreadable or malformed paths (e.g. a NUL byte) instead
    # of raising, so a broken path in the set counts as missing.
    return Path(path).is_file()


@dataclass(frozen=True)
class CheckContext:
    snapshot: LiveSetSnapshot
    #: The folder of the .als file; sample paths in the set can be relative to it.
    project_folder: Path
    #: The project's status ("idea", "in_progress", "mixing", "done").
    status: str | None = None
    #: Only checks whether a file exists, never reads it (paths come from the set file).
    file_exists: Callable[[str], bool] = _is_file


def run_checks(ctx: CheckContext) -> list[Issue]:
    """Every rule's issues, most severe first, in rule order within a severity."""
    order = {rule.id: index for index, rule in enumerate(RULES)}
    issues = [issue for rule in RULES for issue in rule.check(ctx)]
    return sorted(issues, key=lambda i: (SEVERITY_ORDER[i.severity], order[i.rule]))
