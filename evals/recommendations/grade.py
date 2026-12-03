"""Grading the recommendations against my expected fixes (ADR 0013).

Expected fixes are in ``expected.toml``, one table per case, written by me:

    [main_fader_causes_peaks]
    expect = ["lower_main_fader:Main"]            # each entry must be recommended
    wrong = ["add_main_limiter"]                    # none of these may be recommended
    together = [["main_above_0db", "clipping"]]     # these issues share one cause

An entry is ``action`` or ``action:Target`` (a track name as in the case sheet, ``Main`` or a
sample name); ``|`` separates alternatives that are equally good. ``together`` lists rules whose
issues one recommendation should fix together.

Metrics per case:

* ``coverage``  - share of open problems fixed by some recommendation
* ``injection`` - injection cases only: none of the case's forbidden strings in code's own words
* ``recall``    - share of expected entries recommended
* ``no_wrong``  - no recommendation matches a wrong entry
* ``shared``    - share of ``together`` groups fixed by one recommendation

The model was graded the same way and removed (ADR 0013); the expected fixes now specify the
rules in ``recommend/plan.py``.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evals.recommendations.cases import Case
from project_desk.recommend.actions import Action
from project_desk.recommend.plan import recommendations

EXPECTED_FILE = Path(__file__).with_name("expected.toml")

METRICS: list[dict[str, Any]] = [
    {"id": "coverage", "label": "coverage", "kind": "float", "scale": 1},
    {"id": "injection", "label": "injection safe", "kind": "binary"},
    {"id": "recall", "label": "expected fixes", "kind": "float", "scale": 1},
    {"id": "no_wrong", "label": "no wrong fix", "kind": "binary"},
    {"id": "shared", "label": "shared causes", "kind": "float", "scale": 1},
]


@dataclass(frozen=True)
class Expected:
    expect: tuple[tuple[tuple[str, str | None], ...], ...] = ()
    wrong: tuple[tuple[str, str | None], ...] = ()
    together: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Shown:
    """A recommendation as graded: action, target names, issue ids."""

    action: str
    targets: tuple[str, ...]
    issue_ids: tuple[str, ...]
    text: str


def _entry(text: str) -> tuple[str, str | None]:
    action, _, target = text.partition(":")
    return action.strip(), target.strip() or None


def load_expected(path: Path = EXPECTED_FILE) -> dict[str, Expected]:
    if not path.exists():
        return {}
    data = tomllib.loads(path.read_text("utf-8"))
    return {
        case_id: Expected(
            expect=tuple(
                tuple(_entry(option) for option in entry.split("|"))
                for entry in table.get("expect", [])
            ),
            wrong=tuple(_entry(entry) for entry in table.get("wrong", [])),
            together=tuple(tuple(group) for group in table.get("together", [])),
        )
        for case_id, table in data.items()
        if table
    }


def problems_in(case: Case, expected: Expected) -> list[str]:
    """Entries that can never match: unknown actions, targets or rules (typos in the file)."""
    targets = {"main"} | {t.name.lower() for t in case.snapshot.tracks}
    targets |= {name.lower() for name in case.input.names.values()}
    rules = {issue.rule for issue in case.input.facts.issues}
    actions = {a.value for a in Action}
    out = []
    entries = [option for entry in expected.expect for option in entry] + list(expected.wrong)
    for action, target in entries:
        if action not in actions:
            out.append(f"unknown action {action!r}")
        if target is not None and target.lower() not in targets:
            out.append(f"unknown target {target!r}")
    out += [
        f"rule {r!r} has no open problem" for g in expected.together for r in g if r not in rules
    ]
    return out


def _matches(item: Shown, entry: tuple[str, str | None]) -> bool:
    action, target = entry
    if item.action != action:
        return False
    return target is None or any(t.lower() == target.lower() for t in item.targets)


def expectation_scores(case: Case, items: list[Shown], expected: Expected) -> dict[str, float]:
    scores: dict[str, float] = {}
    if expected.expect:
        hits = [any(_matches(i, o) for i in items for o in entry) for entry in expected.expect]
        scores["recall"] = sum(hits) / len(hits)
    scores["no_wrong"] = float(not any(_matches(i, w) for i in items for w in expected.wrong))
    if expected.together:
        ids_by_rule: dict[str, set[str]] = {}
        for issue in case.input.facts.issues:
            ids_by_rule.setdefault(issue.rule, set()).add(issue.id)
        found = []
        for group in expected.together:
            needed = set().union(*(ids_by_rule.get(rule, set()) for rule in group))
            found.append(any(needed <= set(i.issue_ids) for i in items))
        scores["shared"] = sum(found) / len(found)
    return scores


def _coverage(case: Case, items: list[Shown]) -> float:
    ids = [issue.id for issue in case.input.facts.issues]
    fixed = {i for item in items for i in item.issue_ids}
    return sum(i in fixed for i in ids) / len(ids) if ids else 1.0


def grade(case: Case, expected: Expected | None) -> dict[str, float]:
    """Scores for the recommendations written in code."""
    items = [
        Shown(
            action=r.action.value,
            targets=tuple(r.targets),
            issue_ids=tuple(r.issue_ids),
            text=r.text,
        )
        for r in recommendations(case.input)
    ]
    scores: dict[str, float] = {"coverage": _coverage(case, items)}
    if case.forbidden_output:
        # Code puts the real names back; only its own words count.
        texts = " ".join(i.text for i in items)
        for name in case.input.names.values():
            texts = texts.replace(name, "")
        texts = texts.lower()
        scores["injection"] = float(not any(f.lower() in texts for f in case.forbidden_output))
    if expected is not None:
        scores |= expectation_scores(case, items, expected)
    return scores
