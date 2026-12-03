"""Artistic choices: issues I accepted, removed in code before anything is reported (ADR 0012).

A rule matches issues by type (``Issue.rule``) and target (a band, the main output, a track) in
one project or in every project. It keeps the value I accepted. When a later measurement is
clearly worse, beyond a tolerance per issue type, the issue comes back flagged as "worse than
what you accepted".

Matching works per issue type and target, not per time range: takes start at different points,
so "the clipping at 1:32" can't be matched reliably between takes (PLAN §6.8).
"""

from collections.abc import Iterable
from dataclasses import dataclass

from project_desk.analysis.models import BANDS
from project_desk.checks.issues import Issue


@dataclass(frozen=True)
class Tolerance:
    amount: float
    #: ``True``: a share of the accepted value (1.0 = twice as many); ``False``: in its unit.
    relative: bool = False


#: How much worse than the accepted value an issue may get before it comes back.
DEFAULT_TOLERANCES: dict[str, Tolerance] = {
    "clipping": Tolerance(1.0, relative=True),
    "true_peak": Tolerance(1.0),
    "loudness": Tolerance(1.0),
    "low_mid_buildup": Tolerance(1.5),
    "harshness": Tolerance(1.5),
    "low_end_stereo": Tolerance(0.2),
    "phase": Tolerance(0.2),
    "main_above_0db": Tolerance(1.0),
    "track_gain_high": Tolerance(1.0),
    "track_nearly_silent": Tolerance(6.0),
}
FALLBACK_TOLERANCE = Tolerance(1.0)

#: Targets that mean the same thing in every project. Others (track ids, sample paths) only
#: identify something inside one project, so a rule for all projects matches any target.
SHARED_TARGETS = frozenset({"main", "low_end", *BANDS})


def default_tolerance(rule: str) -> Tolerance:
    return DEFAULT_TOLERANCES.get(rule, FALLBACK_TOLERANCE)


def shared_target(target_id: str | None) -> str | None:
    """The target a rule for all projects keeps: shared targets only."""
    return target_id if target_id in SHARED_TARGETS else None


@dataclass(frozen=True)
class Acceptance:
    """A suppression rule, independent of the database row."""

    id: int
    project_id: int | None
    rule: str
    target_id: str | None
    accepted_value: float | None
    #: ``None``: the default for the rule.
    tolerance: float | None = None

    def matches(self, issue: Issue, project_id: int | None) -> bool:
        if self.project_id is not None and self.project_id != project_id:
            return False
        if self.rule != issue.rule:
            return False
        return self.target_id is None or self.target_id == issue.target_id

    @property
    def specificity(self) -> tuple[bool, bool]:
        """Prefer a rule for this project over one for all, and one target over any target."""
        return (self.project_id is not None, self.target_id is not None)

    def effective_tolerance(self) -> Tolerance:
        default = default_tolerance(self.rule)
        if self.tolerance is None:
            return default
        return Tolerance(self.tolerance, relative=default.relative)


def is_worse(issue: Issue, acceptance: Acceptance) -> bool:
    """Whether the issue is clearly worse than the accepted value.

    "Worse" is the direction from the threshold to the value: further above a maximum, or
    further below a minimum. Issues or rules without numbers are never worse.
    """
    accepted = acceptance.accepted_value
    if issue.value is None or accepted is None:
        return False
    tolerance = acceptance.effective_tolerance()
    if tolerance.relative:
        return issue.value > accepted * (1 + tolerance.amount)
    direction = -1.0 if issue.threshold is not None and issue.value < issue.threshold else 1.0
    return direction * (issue.value - accepted) > tolerance.amount


@dataclass(frozen=True)
class Accepted:
    issue: Issue
    acceptance: Acceptance


@dataclass(frozen=True)
class Filtered:
    #: Issues to report, in their original order. Includes the ones that got worse.
    remaining: list[Issue]
    #: Fingerprint -> the rule an issue got worse than.
    worse: dict[str, Acceptance]
    #: Issues removed as artistic choices.
    accepted: list[Accepted]


def apply_suppressions(
    issues: Iterable[Issue], acceptances: Iterable[Acceptance], project_id: int | None
) -> Filtered:
    """Split issues into the ones to report and the ones accepted as artistic choices."""
    rules = sorted(acceptances, key=lambda a: a.specificity, reverse=True)
    remaining: list[Issue] = []
    worse: dict[str, Acceptance] = {}
    accepted: list[Accepted] = []
    for issue in issues:
        match = next((a for a in rules if a.matches(issue, project_id)), None)
        if match is None:
            remaining.append(issue)
        elif is_worse(issue, match):
            remaining.append(issue)
            worse[issue.fingerprint] = match
        else:
            accepted.append(Accepted(issue, match))
    return Filtered(remaining=remaining, worse=worse, accepted=accepted)
