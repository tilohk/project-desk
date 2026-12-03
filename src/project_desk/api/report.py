"""The report on a project's open issues (PLAN §6.9, ADR 0012).

The latest save and the latest take in one list, most severe first, with code's messages. Issues
accepted as artistic choices are never in it; issues that came back worse than accepted say so.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from project_desk.api.deps import SessionDep, not_found
from project_desk.checks import Issue
from project_desk.db.models import Project
from project_desk.review import Source, open_issues

router = APIRouter(tags=["report"])


class ReportIssueOut(BaseModel):
    source: Source
    issue: Issue
    #: The value accepted as an artistic choice, when the issue came back worse than it.
    accepted_value: float | None


class ReportOut(BaseModel):
    issues: list[ReportIssueOut]
    recording_id: int | None
    version_id: int | None


@router.get("/projects/{project_id}/report")
def get_report(project_id: int, session: SessionDep) -> ReportOut:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    report = open_issues(session, project)
    return ReportOut(
        issues=[
            ReportIssueOut(
                source=item.source,
                issue=item.issue,
                accepted_value=None if item.came_back is None else item.came_back.accepted_value,
            )
            for item in report.issues
        ],
        recording_id=report.recording_id,
        version_id=report.version_id,
    )
