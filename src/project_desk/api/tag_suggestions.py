"""Tag suggestions for a project, and my answers to them (PLAN §6.3, ADR 0014).

Suggestions come from the tags on similar projects, in code. Accepting one tags the project;
rejecting one hides it for that project. Both are stored as the history the suggestions are
scored on (``evals/tags``).
"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select

from project_desk.api.deps import SessionDep, not_found
from project_desk.api.schemas import TagOut
from project_desk.db.models import Project, Tag, TagDecision
from project_desk.tagging.service import NotSuggestedError, decide, project_suggestions

router = APIRouter(tags=["tag suggestions"])

#: How many of the similar projects with the tag are named in the reason.
NAMED_PROJECTS = 3


class SimilarProject(BaseModel):
    id: int
    name: str


class TagSuggestionOut(BaseModel):
    tag: TagOut
    lift: float
    #: The most similar projects that have the tag (at most ``NAMED_PROJECTS``).
    similar: list[SimilarProject]
    #: "On 6 of the 10 most similar projects; 19 of 44 tagged projects overall."
    similar_with_tag: int
    similar_count: int
    library_with_tag: int
    library_count: int


class TagDecisionIn(BaseModel):
    decision: Literal["accepted", "rejected"]


@router.get("/projects/{project_id}/tag-suggestions")
def get_tag_suggestions(project_id: int, session: SessionDep) -> list[TagSuggestionOut]:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    suggestions = project_suggestions(session, project)
    tag_ids = {s.tag_id for s in suggestions}
    project_ids = {i for s in suggestions for i in s.similar_with_tag[:NAMED_PROJECTS]}
    tags = {t.id: t for t in session.scalars(select(Tag).where(Tag.id.in_(tag_ids)))}
    names = dict(
        session.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids))).all()
    )
    return [
        TagSuggestionOut(
            tag=TagOut.model_validate(tags[s.tag_id]),
            lift=s.lift,
            similar=[
                SimilarProject(id=i, name=names[i]) for i in s.similar_with_tag[:NAMED_PROJECTS]
            ],
            similar_with_tag=len(s.similar_with_tag),
            similar_count=s.similar_count,
            library_with_tag=s.library_with_tag,
            library_count=s.library_count,
        )
        for s in suggestions
    ]


@router.post("/projects/{project_id}/tag-suggestions/{tag_id}", status_code=204)
def answer_tag_suggestion(
    project_id: int, tag_id: int, body: TagDecisionIn, session: SessionDep
) -> Response:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    if session.get(Tag, tag_id) is None:
        raise not_found("tag")
    try:
        decide(session, project, tag_id, TagDecision(body.decision))
    except NotSuggestedError:
        raise HTTPException(status_code=409, detail="not a current suggestion") from None
    return Response(status_code=204)
