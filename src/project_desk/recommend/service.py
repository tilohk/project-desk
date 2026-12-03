"""Gather a project's recommendation facts from the database (ADR 0013)."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from project_desk.als import LiveSetSnapshot
from project_desk.db.models import Project, ProjectVersion, Recording
from project_desk.recommend.facts import RecommendInput, build_input
from project_desk.review import measurements, open_issues


@dataclass
class ProjectRecommendInput:
    input: RecommendInput
    recording_id: int | None
    version_id: int | None


def project_input(session: Session, project: Project) -> ProjectRecommendInput:
    """The open problems after artistic choices, the latest take and the latest save's tracks."""
    report = open_issues(session, project)
    version = None if report.version_id is None else session.get(ProjectVersion, report.version_id)
    recording = None if report.recording_id is None else session.get(Recording, report.recording_id)
    data = build_input(
        report.issues,
        status=project.status.value,
        snapshot=None if version is None else LiveSetSnapshot.model_validate(version.snapshot),
        take=None if recording is None else measurements(recording),
    )
    return ProjectRecommendInput(data, report.recording_id, report.version_id)
