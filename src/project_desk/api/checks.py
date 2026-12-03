"""Technical checks on the latest version of a project (docs/adr/0009).

Issues accepted as artistic choices are taken out here (ADR 0012) and listed separately.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from project_desk.api.deps import SessionDep, not_found
from project_desk.api.suppressions import Reviewed, reviewed
from project_desk.checks import RULES, Severity
from project_desk.db.models import Project
from project_desk.review import latest_version, review, set_issues

router = APIRouter(tags=["checks"])


class RuleOut(BaseModel):
    id: str
    severity: Severity
    title: str
    description: str


class IssuesOut(Reviewed):
    #: The version that was checked (the latest), or ``None`` for a project without versions.
    version_id: int | None
    #: Every rule, so the UI can show what was checked and explain each one.
    rules: list[RuleOut]


@router.get("/projects/{project_id}/issues")
def project_issues(project_id: int, session: SessionDep) -> IssuesOut:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    version = latest_version(session, project_id)
    rules = [
        RuleOut(id=r.id, severity=r.severity, title=r.title, description=r.description)
        for r in RULES
    ]
    issues = [] if version is None else set_issues(project, version)
    result = reviewed(session, review(session, issues, project_id))
    return IssuesOut(
        issues=result.issues,
        worse=result.worse,
        accepted=result.accepted,
        version_id=None if version is None else version.id,
        rules=rules,
    )
