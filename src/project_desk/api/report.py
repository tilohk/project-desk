"""The report on a project's open issues (PLAN §6.9, ADR 0012).

``GET`` returns the report written in code, or the model's report for exactly these facts if one
was written and accepted before. ``POST`` asks the local model; its answer is checked in code and
logged in ``llm_runs``. Any failure shows the code report, with the reasons.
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
from project_desk.report.facts import ReportItem, Source, code_report
from project_desk.report.llm import (
    FEATURE,
    PROMPT_VERSION,
    ReportResult,
    build_request,
    result_from_response,
    skip_reason,
    write_report,
)
from project_desk.report.service import ProjectReport, project_report

router = APIRouter(tags=["report"])


class ReportIssueOut(BaseModel):
    id: str
    source: Source
    issue: Issue
    #: The value accepted as an artistic choice, when the issue came back worse than it.
    accepted_value: float | None


class ReportOut(BaseModel):
    source: Literal["llm", "code"]
    items: list[ReportItem]
    #: Every open issue, by the id the items use.
    issues: list[ReportIssueOut]
    #: Why the model's text is not shown (not asked yet, failed a check, ...).
    reasons: list[str]
    #: Whether the model may be asked for these facts at all.
    can_write: bool
    model: str
    prompt_version: str
    written_at: datetime | None
    recording_id: int | None
    version_id: int | None


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _out(
    report: ProjectReport, result: ReportResult, settings: Settings, written_at: datetime | None
) -> ReportOut:
    return ReportOut(
        source="llm" if result.source == "llm" else "code",
        items=result.items,
        issues=[
            ReportIssueOut(
                id=issue_id,
                source=item.source,
                issue=item.issue,
                accepted_value=None if item.came_back is None else item.came_back.accepted_value,
            )
            for issue_id, item in report.input.issues.items()
        ],
        reasons=result.reasons,
        can_write=skip_reason(report.input) is None,
        model=settings.llm_model,
        prompt_version=PROMPT_VERSION,
        written_at=written_at,
        recording_id=report.recording_id,
        version_id=report.version_id,
    )


def _project_report(session: Session, project_id: int) -> ProjectReport:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    return project_report(session, project)


@router.get("/projects/{project_id}/report")
def get_report(project_id: int, request: Request, session: SessionDep) -> ReportOut:
    settings = _settings(request)
    report = _project_report(session, project_id)
    reason = skip_reason(report.input)
    if reason is None:
        llm_request = build_request(report.input.facts, model=settings.llm_model)
        run = latest_ok_run(
            session, feature=FEATURE, prompt_version=PROMPT_VERSION, request=llm_request
        )
        if run is not None:
            # Checked again: the checks may have become stricter since it was written.
            result = result_from_response(report.input, llm_request, _stored(run))
            if result.source == "llm":
                return _out(report, result, settings, run.created_at)
        reason = "not written yet"
    result = ReportResult(source="code", items=code_report(report.input), reasons=[reason])
    return _out(report, result, settings, None)


def _stored(run: LLMRun) -> LLMResponse:
    """A logged answer as a response, for checking it again."""
    try:
        data = json.loads(run.output_text)
    except json.JSONDecodeError:
        data = None
    return LLMResponse(
        data=data if isinstance(data, dict) else None,
        text=run.output_text,
        model=run.model,
        stop_reason=run.stop_reason,
    )


def _status(result: ReportResult) -> LLMRunStatus:
    response = result.response
    if response is None or response.stop_reason is None or response.error is not None:
        return LLMRunStatus.ERROR
    if response.stop_reason == "max_tokens":
        return LLMRunStatus.TRUNCATED
    return LLMRunStatus.OK if result.source == "llm" else LLMRunStatus.FAILED_CHECK


@router.post("/projects/{project_id}/report")
def write_project_report(project_id: int, request: Request) -> ReportOut:
    """Ask the local model for a report. Slow (seconds to a minute): the model runs here."""
    settings = _settings(request)
    factory: sessionmaker[Session] = request.app.state.session_factory
    client: LLMClient = request.app.state.llm_client
    # The database is not kept open while the model writes.
    with factory() as session:
        report = _project_report(session, project_id)
    result = write_report(report.input, client, model=settings.llm_model)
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
    return _out(report, result, settings, written_at)
