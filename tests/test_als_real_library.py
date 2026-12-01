"""Checks the parser against a real Ableton library on this machine.

Skipped unless ``PROJECT_DESK_REAL_LIBRARY`` points to a folder (or several, separated by
``:``). Real sets are private, so this never runs in CI:

    PROJECT_DESK_REAL_LIBRARY="$HOME/Music/My Projects" uv run pytest tests/test_als_real_library.py
"""

import os
from pathlib import Path

import pytest

from project_desk.als import AlsParseError, parse_als_file

ROOTS = [Path(p) for p in os.environ.get("PROJECT_DESK_REAL_LIBRARY", "").split(":") if p]

pytestmark = pytest.mark.skipif(not ROOTS, reason="PROJECT_DESK_REAL_LIBRARY not set")


def test_every_real_set_parses_without_errors_or_warnings() -> None:
    files = [path for root in ROOTS for path in root.rglob("*.als")]
    assert files, "no .als files found"

    problems: dict[str, str] = {}
    for path in files:
        try:
            snapshot = parse_als_file(path).snapshot
        except AlsParseError as error:
            problems[str(path)] = f"error: {error}"
            continue
        if snapshot.warnings:
            problems[str(path)] = f"warnings: {', '.join(snapshot.warnings)}"
        elif snapshot.tempo_bpm is None:
            problems[str(path)] = "no tempo"

    assert problems == {}
