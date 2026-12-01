"""Loading, summarizing and storing changes between versions.

No database transaction is held open while the LLM is called: data is read in one transaction,
the call happens outside, and the result is written in a second one.
"""

import logging
import queue
import threading
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.als import LiveSetSnapshot
from project_desk.changes.diff import Change, diff_snapshots
from project_desk.changes.llm_summary import (
    FEATURE,
    PROMPT_VERSION,
    SetContext,
    SummaryResult,
    summarize,
)
from project_desk.changes.template import template_summary
from project_desk.db.models import ChangeSummary, LLMRunStatus, Project, ProjectVersion
from project_desk.db.session import transaction
from project_desk.llm.client import LLMClient
from project_desk.llm.runs import budget_allows, record_run

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMSettings:
    client: LLMClient | None
    model: str
    effort: str
    daily_budget_usd: float


@dataclass
class ChangeView:
    version_id: int
    previous_version_id: int | None
    changes: list[Change]
    template: list[str]
    #: The stored LLM summary, if one exists.
    summary: dict[str, Any] | None = None
    #: Why no LLM summary was made on the last attempt (empty if not attempted or accepted).
    reasons: list[str] = field(default_factory=list)


def previous_version(session: Session, version: ProjectVersion) -> ProjectVersion | None:
    return session.scalars(
        select(ProjectVersion)
        .where(
            ProjectVersion.project_id == version.project_id,
            (ProjectVersion.saved_at < version.saved_at)
            | ((ProjectVersion.saved_at == version.saved_at) & (ProjectVersion.id < version.id)),
        )
        .order_by(ProjectVersion.saved_at.desc(), ProjectVersion.id.desc())
        .limit(1)
    ).first()


@dataclass(frozen=True)
class _Loaded:
    version_id: int
    previous_version_id: int | None
    changes: list[Change]
    context: SetContext
    stored: ChangeSummary | None


def _load(session: Session, version_id: int, model: str) -> _Loaded | None:
    version = session.get(ProjectVersion, version_id)
    if version is None:
        return None
    project = session.get_one(Project, version.project_id)
    new = LiveSetSnapshot.model_validate(version.snapshot)
    previous = previous_version(session, version)
    old = (
        LiveSetSnapshot() if previous is None else LiveSetSnapshot.model_validate(previous.snapshot)
    )
    changes = diff_snapshots(old, new) if previous is not None else []
    stored = None
    if previous is not None:
        stored = session.scalars(
            select(ChangeSummary).where(
                ChangeSummary.version_id == version_id,
                ChangeSummary.previous_version_id == previous.id,
                ChangeSummary.prompt_version == PROMPT_VERSION,
                ChangeSummary.model == model,
            )
        ).first()
    return _Loaded(
        version_id=version_id,
        previous_version_id=None if previous is None else previous.id,
        changes=changes,
        context=SetContext(name=project.name, tempo_bpm=new.tempo_bpm, track_count=len(new.tracks)),
        stored=stored,
    )


def _summary_dict(stored: ChangeSummary) -> dict[str, Any]:
    return {
        "headline": stored.headline,
        "points": stored.points,
        "model": stored.model,
        "created_at": stored.created_at,
    }


def get_changes(factory: sessionmaker[Session], version_id: int, model: str) -> ChangeView | None:
    with factory() as session:
        loaded = _load(session, version_id, model)
    if loaded is None:
        return None
    return ChangeView(
        version_id=version_id,
        previous_version_id=loaded.previous_version_id,
        changes=loaded.changes,
        template=template_summary(loaded.changes) if loaded.previous_version_id else [],
        summary=None if loaded.stored is None else _summary_dict(loaded.stored),
    )


def summarize_version(
    factory: sessionmaker[Session], version_id: int, llm: LLMSettings
) -> ChangeView | None:
    """Create (or return the stored) LLM summary for a version, within budget."""
    view = get_changes(factory, version_id, llm.model)
    if view is None or view.summary is not None or view.previous_version_id is None:
        return view

    with factory() as session:
        loaded = _load(session, version_id, llm.model)
        allowed = llm.client is not None and budget_allows(session, llm.model, llm.daily_budget_usd)
    assert loaded is not None  # noqa: S101 (exists: get_changes found it)
    if llm.client is not None and not allowed:
        view.reasons = ["daily budget reached or unknown model price"]
        return view

    result = summarize(
        loaded.changes,
        loaded.context,
        llm.client if allowed else None,
        model=llm.model,
        effort=llm.effort,
    )
    _store(factory, view, result, llm.model)
    return view


def _store(
    factory: sessionmaker[Session], view: ChangeView, result: SummaryResult, model: str
) -> None:
    view.reasons = result.reasons
    if result.request is None or result.response is None:  # no call was made
        return
    with transaction(factory) as session:
        run = record_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            request=result.request,
            response=result.response,
            status=_status(result),
            check_failures=result.reasons,
        )
        if result.source != "llm" or view.previous_version_id is None:
            return
        stored = ChangeSummary(
            version_id=view.version_id,
            previous_version_id=view.previous_version_id,
            prompt_version=PROMPT_VERSION,
            model=model,
            headline=result.headline,
            points=result.points,
            llm_run_id=run.id,
        )
        session.add(stored)
        session.flush()
        view.summary = _summary_dict(stored)


def _status(result: SummaryResult) -> LLMRunStatus:
    if result.source == "llm":
        return LLMRunStatus.OK
    reasons = result.reasons
    if reasons == ["refusal"]:
        return LLMRunStatus.REFUSAL
    if reasons == ["truncated"]:
        return LLMRunStatus.TRUNCATED
    if any(r.startswith(("error:", "no output", "schema:")) for r in reasons):
        return LLMRunStatus.ERROR
    return LLMRunStatus.FAILED_CHECK


class SummaryWorker:
    """Summarizes new saves in the background so imports never wait for the LLM."""

    def __init__(self, factory: sessionmaker[Session], llm: LLMSettings) -> None:
        self._factory = factory
        self._llm = llm
        self._jobs: queue.Queue[int | None] = queue.Queue()
        self._thread = threading.Thread(target=self._work, name="summaries", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._jobs.put(None)
        self._thread.join(timeout=30)

    def submit(self, version_id: int) -> None:
        self._jobs.put(version_id)

    def _work(self) -> None:
        while (version_id := self._jobs.get()) is not None:
            try:
                view = summarize_version(self._factory, version_id, self._llm)
                if view is not None and view.reasons:
                    logger.info("version %d: template summary (%s)", version_id, view.reasons[0])
            except Exception:
                logger.exception("summary for version %d failed", version_id)
