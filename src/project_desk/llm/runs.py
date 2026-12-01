"""Recording LLM calls and enforcing the daily budget (docs/adr/0006, threat model T13)."""

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from project_desk.db.models import LLMRun, LLMRunStatus
from project_desk.llm.client import LLMRequest, LLMResponse
from project_desk.llm.pricing import PRICES, cost_usd


def start_of_local_day(now: datetime | None = None) -> datetime:
    """Midnight of today in local time, as UTC. The budget resets when my day does."""
    local = (now or datetime.now(UTC)).astimezone()
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def spent_today(session: Session, now: datetime | None = None) -> float:
    since = start_of_local_day(now)
    total = session.scalar(
        select(func.coalesce(func.sum(LLMRun.cost_usd), 0.0)).where(LLMRun.created_at >= since)
    )
    return float(total or 0.0)


def budget_allows(session: Session, model: str, daily_budget_usd: float) -> bool:
    """False when the model has no known price or today's spend reached the budget."""
    if model not in PRICES:
        return False
    return spent_today(session) < daily_budget_usd


def runs_since(session: Session, days: int) -> list[LLMRun]:
    since = datetime.now(UTC) - timedelta(days=days)
    return list(
        session.scalars(
            select(LLMRun).where(LLMRun.created_at >= since).order_by(LLMRun.created_at.desc())
        )
    )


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
        served_model=response.model,
        prompt_version=prompt_version,
        input_hash=hashlib.sha256(
            (request.model + request.system + request.user).encode()
        ).hexdigest(),
        input_text=request.user,
        output_text=response.text,
        status=status,
        check_failures=check_failures,
        stop_reason=response.stop_reason,
        error=response.error,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
        cache_read_tokens=response.cache_read_tokens,
        cache_write_tokens=response.cache_write_tokens,
        # Billed at the served model's price (a fallback model may differ).
        cost_usd=cost_usd(
            response.model,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cache_read_tokens=response.cache_read_tokens,
            cache_write_tokens=response.cache_write_tokens,
        ),
        latency_ms=response.latency_ms,
        request_id=response.request_id,
    )
    session.add(run)
    session.flush()
    return run
