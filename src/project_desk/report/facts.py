"""The facts a report is written from, and the report written in code (PLAN §6.9, ADR 0012).

Code builds everything here: which issues are open (after the artistic choices), their numbers,
and the trend over the project's takes. Names from my files (track names, sample names) are
replaced with placeholders before anything can reach a model (ADR 0007), so text in a file name
can never act as an instruction.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict

from project_desk.analysis.rules import AUDIO_RULES
from project_desk.checks import RULES, Issue, Severity
from project_desk.checks.issues import SEVERITY_ORDER
from project_desk.checks.suppression import Acceptance

Source = Literal["set", "take"]

#: Rule titles and descriptions, written in code.
RULE_TITLES = {r.id: r.title for r in RULES} | {r.id: r.title for r in AUDIO_RULES}
PLACEHOLDER = re.compile(r"\{n\d+\}")
#: Time ranges per issue in the facts; the model gets the count and the first few.
MAX_RANGES = 5


class FactIssue(BaseModel):
    """One open issue as the model sees it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    #: ``set``: the latest save of the Live Set; ``take``: the latest recording.
    source: Source
    rule: str
    title: str
    severity: Severity
    #: For set issues a placeholder such as ``{n1}``; for take issues a label from code.
    target: str | None
    value: float | None
    threshold: float | None
    unit: str | None
    #: Where in the take, in seconds: the first few ranges and how many there are in all.
    ranges: list[tuple[float, float]] = []
    range_count: int = 0
    range_total_s: float = 0.0
    #: Set when I accepted this issue before and it is now clearly worse: the accepted value.
    accepted_value: float | None = None


class TrendPoint(BaseModel):
    """One take of the project, oldest first. The last one is the take the issues are from."""

    model_config = ConfigDict(extra="forbid")

    take: int
    days_before_latest: float
    integrated_lufs: float | None
    true_peak_dbtp: float | None
    clipped_samples: int | None
    open_issues: int


class ProjectFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    tempo_bpm: float | None
    track_count: int | None
    take_count: int
    latest_take_duration_s: float | None


class ReportFacts(BaseModel):
    """Everything a report may say, as JSON for the model."""

    model_config = ConfigDict(extra="forbid")

    project: ProjectFacts
    issues: list[FactIssue]
    trend: list[TrendPoint]


@dataclass(frozen=True)
class OpenIssue:
    """An issue to report, where it comes from, and the rule it came back from (if any)."""

    issue: Issue
    source: Source
    came_back: Acceptance | None = None


@dataclass
class ReportInput:
    """The facts for the model, plus what code needs to check and show the answer."""

    facts: ReportFacts
    #: Issue id (``i1``) -> the issue, in report order.
    issues: dict[str, OpenIssue]
    #: Placeholder -> real name.
    names: dict[str, str] = field(default_factory=dict)

    def unmask(self, text: str) -> str:
        return PLACEHOLDER.sub(lambda m: self.names.get(m.group(0), m.group(0)), text)


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def report_order(issues: list[OpenIssue]) -> list[OpenIssue]:
    """Most severe first; the take before the set within a severity; rule order after that."""
    order = {rule: index for index, rule in enumerate(RULE_TITLES)}
    return sorted(
        issues,
        key=lambda o: (
            SEVERITY_ORDER[o.issue.severity],
            0 if o.source == "take" else 1,
            order.get(o.issue.rule, len(order)),
        ),
    )


def build_input(
    open_issues: list[OpenIssue],
    project: ProjectFacts,
    trend: list[TrendPoint],
) -> ReportInput:
    """Number the issues in report order and mask every name from my files."""
    tokens: dict[str, str] = {}

    def token(name: str) -> str:
        if name not in tokens:
            tokens[name] = f"{{n{len(tokens) + 1}}}"
        return tokens[name]

    by_id: dict[str, OpenIssue] = {}
    facts: list[FactIssue] = []
    for index, item in enumerate(report_order(open_issues), start=1):
        issue_id = f"i{index}"
        issue = item.issue
        by_id[issue_id] = item
        # Take issue targets are labels written in code ("main output", "200 Hz to 500 Hz").
        # Set issue targets are names from the Live Set.
        target = issue.target
        if target is not None and item.source == "set":
            target = token(target)
        facts.append(
            FactIssue(
                id=issue_id,
                source=item.source,
                rule=issue.rule,
                title=RULE_TITLES.get(issue.rule, issue.rule),
                severity=issue.severity,
                target=target,
                value=_rounded(issue.value),
                threshold=_rounded(issue.threshold),
                unit=issue.unit,
                ranges=[(round(r.start_s, 1), round(r.end_s, 1)) for r in issue.time_ranges][
                    :MAX_RANGES
                ],
                range_count=len(issue.time_ranges),
                range_total_s=round(sum(r.end_s - r.start_s for r in issue.time_ranges), 1),
                accepted_value=None if item.came_back is None else item.came_back.accepted_value,
            )
        )
    return ReportInput(
        facts=ReportFacts(project=project, issues=facts, trend=trend),
        issues=by_id,
        names={placeholder: name for name, placeholder in tokens.items()},
    )


class ReportItem(BaseModel):
    """One entry of a report: text and the issues it is based on."""

    text: str
    issue_ids: list[str]


def code_report(report_input: ReportInput) -> list[ReportItem]:
    """The report without a model: one row per issue, in report order, with code's messages."""
    items = []
    for issue_id, item in report_input.issues.items():
        text = item.issue.message
        if item.came_back is not None and item.came_back.accepted_value is not None:
            accepted = f"{item.came_back.accepted_value:g} {item.issue.unit or ''}".strip()
            text = f"{text} (worse than the accepted {accepted})"
        items.append(ReportItem(text=text, issue_ids=[issue_id]))
    return items
