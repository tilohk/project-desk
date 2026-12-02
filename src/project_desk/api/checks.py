"""Technical checks on the latest version of a project (docs/adr/0009)."""

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from project_desk.als import LiveSetSnapshot
from project_desk.api.deps import SessionDep, not_found
from project_desk.checks import RULES, CheckContext, Issue, Severity, run_checks
from project_desk.db.models import Project, ProjectVersion

router = APIRouter(tags=["checks"])


class RuleOut(BaseModel):
    id: str
    severity: Severity
    title: str
    description: str


class IssuesOut(BaseModel):
    #: The version that was checked (the latest), or ``None`` for a project without versions.
    version_id: int | None
    issues: list[Issue]
    #: Every rule, so the UI can show what was checked and explain each one.
    rules: list[RuleOut]


@router.get("/projects/{project_id}/issues")
def project_issues(project_id: int, session: SessionDep) -> IssuesOut:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    version = session.scalars(
        select(ProjectVersion)
        .where(ProjectVersion.project_id == project_id)
        .order_by(ProjectVersion.saved_at.desc(), ProjectVersion.id.desc())
        .limit(1)
    ).first()
    rules = [
        RuleOut(id=r.id, severity=r.severity, title=r.title, description=r.description)
        for r in RULES
    ]
    if version is None:
        return IssuesOut(version_id=None, issues=[], rules=rules)
    ctx = CheckContext(
        snapshot=LiveSetSnapshot.model_validate(version.snapshot),
        project_folder=Path(project.folder),
        status=project.status.value,
    )
    return IssuesOut(version_id=version.id, issues=run_checks(ctx), rules=rules)
