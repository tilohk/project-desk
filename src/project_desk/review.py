"""The issues of a project, after its artistic choices (PLAN §6.8, ADR 0012).

One place computes what the checks, the take pages and the report show: set checks on the latest
save, audio rules on a take, and the suppression rules that apply to the project.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from project_desk.als import LiveSetSnapshot
from project_desk.analysis.models import AudioMeasurements
from project_desk.analysis.rules import (
    AUDIO_RULES,
    AudioContext,
    ReferenceProfile,
    run_audio_rules,
)
from project_desk.checks import RULES, CheckContext, Issue, run_checks
from project_desk.checks.issues import SEVERITY_ORDER
from project_desk.checks.suppression import Acceptance, Filtered, apply_suppressions
from project_desk.db.models import (
    AnalysisStatus,
    Project,
    ProjectVersion,
    Recording,
    SuppressionRule,
)
from project_desk.recordings import project_genres, reference_profile


def acceptance(rule: SuppressionRule) -> Acceptance:
    return Acceptance(
        id=rule.id,
        project_id=rule.project_id,
        rule=rule.rule,
        target_id=rule.target_id,
        accepted_value=rule.accepted_value,
        tolerance=rule.tolerance,
    )


def suppression_rules(session: Session, project_id: int | None) -> list[SuppressionRule]:
    """The rules for this project and the ones for every project, oldest first."""
    scope: ColumnElement[bool] = SuppressionRule.project_id.is_(None)
    if project_id is not None:
        scope = or_(scope, SuppressionRule.project_id == project_id)
    return list(session.scalars(select(SuppressionRule).where(scope).order_by(SuppressionRule.id)))


def review(session: Session, issues: list[Issue], project_id: int | None) -> Filtered:
    rules = [acceptance(rule) for rule in suppression_rules(session, project_id)]
    return apply_suppressions(issues, rules, project_id)


def latest_version(session: Session, project_id: int) -> ProjectVersion | None:
    return session.scalars(
        select(ProjectVersion)
        .where(ProjectVersion.project_id == project_id)
        .order_by(ProjectVersion.saved_at.desc(), ProjectVersion.id.desc())
        .limit(1)
    ).first()


def set_issues(project: Project, version: ProjectVersion) -> list[Issue]:
    ctx = CheckContext(
        snapshot=LiveSetSnapshot.model_validate(version.snapshot),
        project_folder=Path(project.folder),
        status=project.status.value,
    )
    return run_checks(ctx)


def measurements(recording: Recording) -> AudioMeasurements | None:
    if recording.measurements is None:
        return None
    return AudioMeasurements.model_validate(recording.measurements)


def take_issues(m: AudioMeasurements | None, reference: ReferenceProfile | None) -> list[Issue]:
    if m is None:
        return []
    return run_audio_rules(AudioContext(measurements=m, reference=reference))


class Profiles:
    """Genres and reference profiles per project, looked up once per request."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._cache: dict[int, tuple[list[str], ReferenceProfile | None]] = {}

    def get(self, project_id: int | None) -> tuple[list[str], ReferenceProfile | None]:
        if project_id is None:
            return [], None
        if project_id not in self._cache:
            genres = project_genres(self._session, project_id)
            self._cache[project_id] = (genres, reference_profile(self._session, genres))
        return self._cache[project_id]


def recording_issues(session: Session, recording: Recording) -> list[Issue]:
    _, profile = Profiles(session).get(recording.project_id)
    return take_issues(measurements(recording), profile)


def project_takes(session: Session, project_id: int, limit: int) -> list[Recording]:
    """The project's analysed takes, newest first."""
    return list(
        session.scalars(
            select(Recording)
            .where(
                Recording.project_id == project_id,
                Recording.analysis_status == AnalysisStatus.DONE,
            )
            .order_by(Recording.started_at.desc())
            .limit(limit)
        )
    )


Source = Literal["set", "take"]
#: Set rules, then audio rules: the order within a severity.
RULE_ORDER = {
    rule: index for index, rule in enumerate([r.id for r in RULES] + [r.id for r in AUDIO_RULES])
}


@dataclass(frozen=True)
class OpenIssue:
    """An issue to report, where it comes from, and the rule it came back from (if any)."""

    issue: Issue
    source: Source
    came_back: Acceptance | None = None


@dataclass
class OpenIssues:
    #: In report order.
    issues: list[OpenIssue]
    #: The take the audio issues come from, and the save the set issues come from.
    recording_id: int | None
    version_id: int | None


def report_order(issues: list[OpenIssue]) -> list[OpenIssue]:
    """Most severe first; the take before the set within a severity; rule order after that."""
    return sorted(
        issues,
        key=lambda o: (
            SEVERITY_ORDER[o.issue.severity],
            0 if o.source == "take" else 1,
            RULE_ORDER.get(o.issue.rule, len(RULE_ORDER)),
        ),
    )


def _open(filtered: Filtered, source: Source) -> list[OpenIssue]:
    return [
        OpenIssue(issue=issue, source=source, came_back=filtered.worse.get(issue.fingerprint))
        for issue in filtered.remaining
    ]


def open_issues(session: Session, project: Project) -> OpenIssues:
    """The open issues of the latest save and the latest take, without the artistic choices."""
    issues: list[OpenIssue] = []
    version = latest_version(session, project.id)
    if version is not None:
        issues += _open(review(session, set_issues(project, version), project.id), "set")
    takes = project_takes(session, project.id, 1)
    latest = takes[0] if takes else None
    if latest is not None:
        issues += _open(review(session, recording_issues(session, latest), project.id), "take")
    return OpenIssues(
        issues=report_order(issues),
        recording_id=None if latest is None else latest.id,
        version_id=None if version is None else version.id,
    )
