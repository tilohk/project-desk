"""Recording LLM calls: what was sent, what came back, how long it took (docs/adr/0007)."""

import hashlib
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from project_desk.db.models import LLMRun, LLMRunStatus
from project_desk.llm.client import LLMRequest, LLMResponse


def start_of_local_day(now: datetime | None = None) -> datetime:
    """Midnight of today in local time, as UTC."""
    local = (now or datetime.now(UTC)).astimezone()
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def runs_today(session: Session) -> dict[LLMRunStatus, int]:
    rows = session.execute(
        select(LLMRun.status, func.count())
        .where(LLMRun.created_at >= start_of_local_day())
        .group_by(LLMRun.status)
    )
    return {row[0]: row[1] for row in rows}


def input_hash(request: LLMRequest) -> str:
    """Identifies a request: same model, prompt and input give the same hash."""
    return hashlib.sha256((request.model + request.system + request.user).encode()).hexdigest()


def latest_ok_run(
    session: Session, *, feature: str, prompt_version: str, request: LLMRequest
) -> LLMRun | None:
    """The last accepted answer to exactly this request, so it is not asked again."""
    return session.scalars(
        select(LLMRun)
        .where(
            LLMRun.feature == feature,
            LLMRun.prompt_version == prompt_version,
            LLMRun.input_hash == input_hash(request),
            LLMRun.status == LLMRunStatus.OK,
        )
        .order_by(LLMRun.id.desc())
        .limit(1)
    ).first()


def record_run(
    session: Session,
    *,
    feature: str,
    prompt_version: str,
    request: LLMRequest,
    response: LLMResponse,
    status: LLMRunStatus,
    check_failures: list[str],
) -> LLMRun:
    run = LLMRun(
        feature=feature,
        model=request.model,
        prompt_version=prompt_version,
        input_hash=input_hash(request),
        input_text=request.user,
        output_text=response.text,
        status=status,
        check_failures=check_failures,
        stop_reason=response.stop_reason,
        error=response.error,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
        latency_ms=response.latency_ms,
    )
    session.add(run)
    session.flush()
    return run
