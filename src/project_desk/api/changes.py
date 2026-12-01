"""Changes between versions, LLM summaries and LLM usage."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import func, select

from project_desk.api.deps import SessionDep, not_found
from project_desk.changes.diff import FactValue
from project_desk.changes.service import ChangeView, LLMSettings, get_changes, summarize_version
from project_desk.db.models import LLMRun, LLMRunStatus
from project_desk.llm.runs import spent_today, start_of_local_day

router = APIRouter(tags=["changes"])


class ChangeOut(BaseModel):
    id: str
    kind: str
    track: str | None
    facts: dict[str, FactValue]


class SummaryPoint(BaseModel):
    text: str
    change_ids: list[str]


class SummaryOut(BaseModel):
    headline: str
    points: list[SummaryPoint]
    model: str
    created_at: datetime


class ChangesOut(BaseModel):
    version_id: int
    previous_version_id: int | None
    changes: list[ChangeOut]
    template: list[str]
    summary: SummaryOut | None
    #: Why the last attempt fell back to the template (only after a summary request).
    reasons: list[str]
    llm_enabled: bool


class RunOut(BaseModel):
    id: int
    feature: str
    model: str
    served_model: str
    status: LLMRunStatus
    check_failures: list[str]
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    latency_ms: int
    created_at: datetime


class UsageOut(BaseModel):
    enabled: bool
    model: str
    daily_budget_usd: float
    spent_today_usd: float
    runs_today: int
    recent_runs: list[RunOut]


def _llm(request: Request) -> LLMSettings:
    llm: LLMSettings = request.app.state.llm
    return llm


def _out(view: ChangeView, llm: LLMSettings) -> ChangesOut:
    summary: dict[str, Any] | None = view.summary
    return ChangesOut(
        version_id=view.version_id,
        previous_version_id=view.previous_version_id,
        changes=[ChangeOut.model_validate(c.model_dump()) for c in view.changes],
        template=view.template,
        summary=None if summary is None else SummaryOut.model_validate(summary),
        reasons=view.reasons,
        llm_enabled=llm.client is not None,
    )


@router.get("/versions/{version_id}/changes")
def version_changes(version_id: int, request: Request) -> ChangesOut:
    llm = _llm(request)
    view = get_changes(request.app.state.session_factory, version_id, llm.model)
    if view is None:
        raise not_found("version")
    return _out(view, llm)


@router.post("/versions/{version_id}/summary")
async def create_summary(version_id: int, request: Request) -> ChangesOut:
    llm = _llm(request)
    view = await run_in_threadpool(
        summarize_version, request.app.state.session_factory, version_id, llm
    )
    if view is None:
        raise not_found("version")
    return _out(view, llm)


@router.get("/llm/usage")
def llm_usage(request: Request, session: SessionDep) -> UsageOut:
    llm = _llm(request)
    runs_today = session.scalar(
        select(func.count()).select_from(LLMRun).where(LLMRun.created_at >= start_of_local_day())
    )
    recent = session.scalars(select(LLMRun).order_by(LLMRun.created_at.desc()).limit(20))
    return UsageOut(
        enabled=llm.client is not None,
        model=llm.model,
        daily_budget_usd=llm.daily_budget_usd,
        spent_today_usd=round(spent_today(session), 4),
        runs_today=runs_today or 0,
        recent_runs=[RunOut.model_validate(run, from_attributes=True) for run in recent],
    )
