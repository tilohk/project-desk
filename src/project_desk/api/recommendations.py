"""Recommendations for a project's open problems (PLAN §6.10, ADR 0013).

``GET`` returns the baseline written in code, or the model's recommendations for exactly these
facts if they were written and accepted before. ``POST`` asks the local model; its answer is
checked in code and logged in ``llm_runs``. Any failure shows the baseline, with the reasons.
"""

import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from project_desk.api.deps import SessionDep, not_found
from project_desk.checks import Issue
from project_desk.config import Settings
from project_desk.db.models import LLMRun, LLMRunStatus, Project
from project_desk.llm.client import LLMClient, LLMResponse
from project_desk.llm.runs import latest_ok_run, record_run
from project_desk.recommend.llm import (
    FEATURE,
    PROMPT_VERSION,
    Recommendation,
    RecommendResult,
    build_request,
    code_recommendations,
    recommend,
    result_from_response,
    skip_reason,
)
from project_desk.recommend.service import ProjectRecommendInput, project_input
from project_desk.review import Source

router = APIRouter(tags=["recommendations"])


class ProblemOut(BaseModel):
    id: str
    source: Source
    issue: Issue


class RecommendationsOut(BaseModel):
    source: Literal["llm", "code"]
    items: list[Recommendation]
    #: The open problems the items refer to, by id.
    problems: list[ProblemOut]
    #: Why the model's recommendations are not shown (not asked yet, failed a check, ...).
    reasons: list[str]
    can_ask: bool
    model: str
    prompt_version: str
    written_at: datetime | None


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _project_input(session: Session, project_id: int) -> ProjectRecommendInput:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    return project_input(session, project)


def _out(
    data: ProjectRecommendInput,
    result: RecommendResult,
    settings: Settings,
    written_at: datetime | None,
) -> RecommendationsOut:
    return RecommendationsOut(
        source="llm" if result.source == "llm" else "code",
        items=result.items,
        problems=[
            ProblemOut(id=issue_id, source=item.source, issue=item.issue)
            for issue_id, item in data.input.issues.items()
        ],
        reasons=result.reasons,
        can_ask=skip_reason(data.input) is None,
        model=settings.llm_model,
        prompt_version=PROMPT_VERSION,
        written_at=written_at,
    )


def _stored(run: LLMRun) -> LLMResponse:
    """A logged answer as a response, for checking it again."""
    try:
        parsed = json.loads(run.output_text)
    except json.JSONDecodeError:
        parsed = None
    return LLMResponse(
        data=parsed if isinstance(parsed, dict) else None,
        text=run.output_text,
        model=run.model,
        stop_reason=run.stop_reason,
    )


@router.get("/projects/{project_id}/recommendations")
def get_recommendations(
    project_id: int, request: Request, session: SessionDep
) -> RecommendationsOut:
    settings = _settings(request)
    data = _project_input(session, project_id)
    reason = skip_reason(data.input)
    if reason is None:
        llm_request = build_request(data.input.facts, model=settings.llm_model)
        run = latest_ok_run(
            session, feature=FEATURE, prompt_version=PROMPT_VERSION, request=llm_request
        )
        if run is not None:
            # Checked again: the checks may have become stricter since it was written.
            result = result_from_response(data.input, llm_request, _stored(run))
            if result.source == "llm":
                return _out(data, result, settings, run.created_at)
        reason = "not asked yet"
    result = RecommendResult(
        source="code", items=code_recommendations(data.input), reasons=[reason]
    )
    return _out(data, result, settings, None)


def _status(result: RecommendResult) -> LLMRunStatus:
    response = result.response
    if response is None or response.stop_reason is None or response.error is not None:
        return LLMRunStatus.ERROR
    if response.stop_reason == "max_tokens":
        return LLMRunStatus.TRUNCATED
    return LLMRunStatus.OK if result.source == "llm" else LLMRunStatus.FAILED_CHECK


@router.post("/projects/{project_id}/recommendations")
def ask_for_recommendations(project_id: int, request: Request) -> RecommendationsOut:
    """Ask the local model. Slow (up to minutes): the model runs on this machine."""
    settings = _settings(request)
    factory: sessionmaker[Session] = request.app.state.session_factory
    client: LLMClient = request.app.state.llm_client
    # The database is not kept open while the model writes.
    with factory() as session:
        data = _project_input(session, project_id)
    result = recommend(data.input, client, model=settings.llm_model)
    written_at = None
    if result.request is not None and result.response is not None:
        with factory() as session, session.begin():
            run = record_run(
                session,
                feature=FEATURE,
                prompt_version=PROMPT_VERSION,
                request=result.request,
                response=result.response,
                status=_status(result),
                check_failures=result.reasons,
            )
            written_at = run.created_at if result.source == "llm" else None
    return _out(data, result, settings, written_at)
