"""Recommendations for a project's open problems (PLAN §6.10, ADR 0013).

Technical fixes written in code (``recommend/plan.py``), for the open problems after artistic
choices. No model is involved: the local model did not beat these rules in the eval.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from project_desk.api.deps import SessionDep, not_found
from project_desk.checks import Issue
from project_desk.db.models import Project
from project_desk.recommend.plan import Recommendation, recommendations
from project_desk.recommend.service import project_input
from project_desk.review import Source

router = APIRouter(tags=["recommendations"])


class ProblemOut(BaseModel):
    id: str
    source: Source
    issue: Issue


class RecommendationsOut(BaseModel):
    items: list[Recommendation]
    #: The open problems the items refer to, by id.
    problems: list[ProblemOut]


@router.get("/projects/{project_id}/recommendations")
def get_recommendations(project_id: int, session: SessionDep) -> RecommendationsOut:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    data = project_input(session, project).input
    return RecommendationsOut(
        items=recommendations(data),
        problems=[
            ProblemOut(id=issue_id, source=item.source, issue=item.issue)
            for issue_id, item in data.issues.items()
        ],
    )
