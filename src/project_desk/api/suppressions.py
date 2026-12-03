"""Artistic choices: accept an issue, change or undo the rule (PLAN §6.8, ADR 0012).

A rule is made from an issue the server computes itself (from a project's latest save or from a
take), so the accepted value is always a measured one, never a number sent by the browser.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from project_desk.api.deps import SessionDep, not_found
from project_desk.checks import Issue
from project_desk.checks.suppression import Filtered, default_tolerance, shared_target
from project_desk.db.models import Project, Recording, SuppressionRule
from project_desk.review import (
    latest_version,
    recording_issues,
    set_issues,
    suppression_rules,
)

router = APIRouter(tags=["suppressions"])

Reason = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class Scope(StrEnum):
    PROJECT = "project"
    ALL = "all"


class SuppressionOut(BaseModel):
    id: int
    scope: Scope
    project_id: int | None
    project_name: str | None
    rule: str
    target_id: str | None
    target: str | None
    accepted_value: float | None
    unit: str | None
    #: The tolerance in use (the rule's own, or the default for the issue type).
    tolerance: float
    #: ``True`` when the tolerance is a share of the accepted value (1.0 = twice as many).
    tolerance_relative: bool
    tolerance_is_default: bool
    reason: str | None
    created_at: datetime


class AcceptedOut(BaseModel):
    """An issue removed as an artistic choice, with the rule that removed it."""

    issue: Issue
    suppression: SuppressionOut


class WorseOut(BaseModel):
    """An issue that came back: clearly worse than the value I accepted."""

    fingerprint: str
    suppression: SuppressionOut


class Reviewed(BaseModel):
    """Issues after the artistic choices: the ones to show, and the ones accepted."""

    issues: list[Issue]
    worse: list[WorseOut]
    accepted: list[AcceptedOut]


def suppression_out(rule: SuppressionRule) -> SuppressionOut:
    default = default_tolerance(rule.rule)
    project = rule.project_id
    return SuppressionOut(
        id=rule.id,
        scope=Scope.ALL if project is None else Scope.PROJECT,
        project_id=project,
        project_name=None if project is None else _project_name(rule),
        rule=rule.rule,
        target_id=rule.target_id,
        target=rule.target,
        accepted_value=rule.accepted_value,
        unit=rule.unit,
        tolerance=default.amount if rule.tolerance is None else rule.tolerance,
        tolerance_relative=default.relative,
        tolerance_is_default=rule.tolerance is None,
        reason=rule.reason,
        created_at=rule.created_at,
    )


def _project_name(rule: SuppressionRule) -> str | None:
    session = Session.object_session(rule)
    project = None if session is None else session.get(Project, rule.project_id)
    return None if project is None else project.name


def reviewed(session: Session, filtered: Filtered) -> Reviewed:
    def out(rule_id: int) -> SuppressionOut:
        rule = session.get(SuppressionRule, rule_id)
        assert rule is not None  # noqa: S101 (loaded by the same request)
        return suppression_out(rule)

    return Reviewed(
        issues=filtered.remaining,
        worse=[WorseOut(fingerprint=fp, suppression=out(a.id)) for fp, a in filtered.worse.items()],
        accepted=[
            AcceptedOut(issue=item.issue, suppression=out(item.acceptance.id))
            for item in filtered.accepted
        ],
    )


class SuppressionIn(BaseModel):
    """Accept one issue, found by fingerprint in a project's latest save or in a take."""

    model_config = ConfigDict(extra="forbid")

    fingerprint: Annotated[str, StringConstraints(min_length=1, max_length=1100)]
    project_id: int | None = None
    recording_id: int | None = None
    scope: Scope = Scope.PROJECT
    reason: Reason | None = None
    tolerance: Annotated[float, Field(ge=0, le=1000)] | None = None

    @model_validator(mode="after")
    def one_source(self) -> "SuppressionIn":
        if (self.project_id is None) == (self.recording_id is None):
            msg = "give either project_id (set checks) or recording_id (a take)"
            raise ValueError(msg)
        return self


class SuppressionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason | None = None
    #: ``None`` sets the default tolerance again.
    tolerance: Annotated[float, Field(ge=0, le=1000)] | None = None


def _source_issues(session: Session, body: SuppressionIn) -> tuple[int | None, list[Issue]]:
    """The project the issue belongs to, and the issues it is looked up in."""
    if body.recording_id is not None:
        recording = session.get(Recording, body.recording_id)
        if recording is None:
            raise not_found("recording")
        return recording.project_id, recording_issues(session, recording)
    project = session.get(Project, body.project_id)
    if project is None:
        raise not_found("project")
    version = latest_version(session, project.id)
    return project.id, [] if version is None else set_issues(project, version)


@router.get("/suppressions")
def list_suppressions(session: SessionDep, project_id: int | None = None) -> list[SuppressionOut]:
    """Every rule, or the rules that apply to one project (its own and the ones for all)."""
    if project_id is None:
        rules = list(session.scalars(select(SuppressionRule).order_by(SuppressionRule.id)))
    else:
        rules = suppression_rules(session, project_id)
    return [suppression_out(rule) for rule in rules]


@router.post("/suppressions", status_code=201)
def create_suppression(body: SuppressionIn, session: SessionDep) -> SuppressionOut:
    project_id, issues = _source_issues(session, body)
    issue = next((i for i in issues if i.fingerprint == body.fingerprint), None)
    if issue is None:
        raise HTTPException(status_code=404, detail="no such issue in this save or take")
    if body.scope is Scope.PROJECT and project_id is None:
        raise HTTPException(
            status_code=409, detail="the take has no project; assign it or accept for all projects"
        )
    per_project = body.scope is Scope.PROJECT
    target_id = issue.target_id if per_project else shared_target(issue.target_id)
    rule = SuppressionRule(
        project_id=project_id if per_project else None,
        rule=issue.rule,
        target_id=target_id,
        target=issue.target[:256] if issue.target and target_id is not None else None,
        accepted_value=issue.value,
        unit=issue.unit,
        tolerance=body.tolerance,
        reason=body.reason or None,
    )
    session.add(rule)
    session.flush()
    return suppression_out(rule)


def _get(session: Session, suppression_id: int) -> SuppressionRule:
    rule = session.get(SuppressionRule, suppression_id)
    if rule is None:
        raise not_found("suppression rule")
    return rule


@router.patch("/suppressions/{suppression_id}")
def update_suppression(
    suppression_id: int, body: SuppressionPatch, session: SessionDep
) -> SuppressionOut:
    """Change the reason or the tolerance. Fields left out stay as they are."""
    rule = _get(session, suppression_id)
    if "reason" in body.model_fields_set:
        rule.reason = body.reason or None
    if "tolerance" in body.model_fields_set:
        rule.tolerance = body.tolerance
    session.flush()
    return suppression_out(rule)


@router.delete("/suppressions/{suppression_id}", status_code=204)
def delete_suppression(suppression_id: int, session: SessionDep) -> Response:
    """Undo an artistic choice: the issues it removed are reported again."""
    session.delete(_get(session, suppression_id))
    return Response(status_code=204)
