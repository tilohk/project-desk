"""Gather a project's report facts from the database (PLAN §6.9, ADR 0012)."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from project_desk.checks.suppression import Filtered
from project_desk.db.models import AnalysisStatus, Project, Recording
from project_desk.report.facts import (
    OpenIssue,
    ProjectFacts,
    ReportInput,
    Source,
    TrendPoint,
    build_input,
)
from project_desk.review import (
    Profiles,
    latest_version,
    measurements,
    project_takes,
    review,
    set_issues,
    take_issues,
)

#: Takes in the trend, the latest included.
TREND_TAKES = 5
SECONDS_PER_DAY = 86_400


@dataclass
class ProjectReport:
    input: ReportInput
    #: The take the audio issues come from, and the save the set issues come from.
    recording_id: int | None
    version_id: int | None


def _open(filtered: Filtered, source: Source) -> list[OpenIssue]:
    return [
        OpenIssue(issue=issue, source=source, came_back=filtered.worse.get(issue.fingerprint))
        for issue in filtered.remaining
    ]


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def project_report(session: Session, project: Project) -> ProjectReport:
    """The open issues of the latest save and the latest take, and the trend over the takes.

    Issues accepted as artistic choices are removed here, before any text is written.
    """
    version = latest_version(session, project.id)
    open_issues: list[OpenIssue] = []
    if version is not None:
        open_issues = _open(review(session, set_issues(project, version), project.id), "set")

    takes = project_takes(session, project.id, TREND_TAKES)  # newest first
    latest = takes[0] if takes else None
    _, profile = Profiles(session).get(project.id)
    trend: list[TrendPoint] = []
    for number, take in enumerate(reversed(takes), start=1):
        m = measurements(take)
        filtered = review(session, take_issues(m, profile), project.id)
        if take is latest:
            open_issues += _open(filtered, "take")
        days = (takes[0].started_at - take.started_at).total_seconds() / SECONDS_PER_DAY
        trend.append(
            TrendPoint(
                take=number,
                days_before_latest=round(days, 1),
                integrated_lufs=None if m is None else _rounded(m.integrated_lufs),
                true_peak_dbtp=None if m is None else _rounded(m.true_peak_dbtp),
                clipped_samples=None if m is None else m.clipped_samples,
                open_issues=len(filtered.remaining),
            )
        )

    take_count = session.scalar(
        select(func.count())
        .select_from(Recording)
        .where(Recording.project_id == project.id, Recording.analysis_status == AnalysisStatus.DONE)
    )
    facts = ProjectFacts(
        status=project.status.value,
        tempo_bpm=project.tempo_bpm,
        track_count=project.track_count,
        take_count=take_count or 0,
        latest_take_duration_s=None if latest is None else round(latest.duration_s, 1),
    )
    return ProjectReport(
        input=build_input(open_issues, facts, trend),
        recording_id=None if latest is None else latest.id,
        version_id=None if version is None else version.id,
    )
