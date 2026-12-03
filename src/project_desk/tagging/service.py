"""Gather the tag history from the database and record my answers (ADR 0014)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from project_desk.als import LiveSetSnapshot
from project_desk.db.models import (
    Project,
    ProjectTag,
    ProjectVersion,
    TagDecision,
    TagSource,
    TagSuggestionDecision,
)
from project_desk.db.types import utc_now
from project_desk.tagging.features import Features, set_features
from project_desk.tagging.suggest import LibraryProject, Suggestion, suggest

#: Features by (version id, project name). Snapshots never change, so entries stay valid; the
#: cache is cleared when it grows past this size (a library has some hundreds of sets).
_CACHE_LIMIT = 4096
_features_cache: dict[tuple[int, str], Features] = {}


class NotSuggestedError(Exception):
    """The tag is not a current suggestion for the project."""


def _features(version_id: int, name: str, snapshot: dict[str, object]) -> Features:
    key = (version_id, name)
    if key not in _features_cache:
        if len(_features_cache) >= _CACHE_LIMIT:
            _features_cache.clear()
        _features_cache[key] = set_features(LiveSetSnapshot.model_validate(snapshot), name)
    return _features_cache[key]


def library(session: Session) -> list[LibraryProject]:
    """Every project with a parsed save, with its tags (missing files too: their tags count)."""
    latest = (
        select(ProjectVersion.project_id, func.max(ProjectVersion.saved_at).label("saved_at"))
        .group_by(ProjectVersion.project_id)
        .subquery()
    )
    rows = session.execute(
        select(Project.id, Project.name, ProjectVersion.id, ProjectVersion.snapshot)
        .join(latest, latest.c.project_id == Project.id)
        .join(
            ProjectVersion,
            (ProjectVersion.project_id == Project.id)
            & (ProjectVersion.saved_at == latest.c.saved_at),
        )
        .order_by(Project.id, ProjectVersion.id.desc())
    ).all()
    tags: dict[int, set[int]] = {}
    for project_id, tag_id in session.execute(select(ProjectTag.project_id, ProjectTag.tag_id)):
        tags.setdefault(project_id, set()).add(tag_id)
    projects: dict[int, LibraryProject] = {}
    for project_id, name, version_id, snapshot in rows:
        if project_id in projects:  # two versions saved at the same time: the newest id wins
            continue
        projects[project_id] = LibraryProject(
            id=project_id,
            features=_features(version_id, name, snapshot),
            tag_ids=frozenset(tags.get(project_id, ())),
        )
    return list(projects.values())


def rejected_tags(session: Session, project_id: int) -> frozenset[int]:
    return frozenset(
        session.scalars(
            select(TagSuggestionDecision.tag_id).where(
                TagSuggestionDecision.project_id == project_id,
                TagSuggestionDecision.decision == TagDecision.REJECTED,
            )
        )
    )


def project_suggestions(session: Session, project: Project) -> list[Suggestion]:
    projects = library(session)
    if not any(p.id == project.id for p in projects):
        return []
    return suggest(project.id, projects, rejected=rejected_tags(session, project.id))


def decide(session: Session, project: Project, tag_id: int, decision: TagDecision) -> None:
    """Record my answer; accepting also tags the project (marked as an accepted suggestion)."""
    current = {s.tag_id: s for s in project_suggestions(session, project)}
    if tag_id not in current:
        raise NotSuggestedError
    # An earlier answer exists when an accepted tag was removed and is suggested again.
    row = session.scalars(
        select(TagSuggestionDecision).where(
            TagSuggestionDecision.project_id == project.id, TagSuggestionDecision.tag_id == tag_id
        )
    ).first()
    if row is None:
        row = TagSuggestionDecision(project_id=project.id, tag_id=tag_id)
        session.add(row)
    row.decision = decision
    row.score = current[tag_id].lift
    row.created_at = utc_now()
    if decision is TagDecision.ACCEPTED:
        session.add(
            ProjectTag(project_id=project.id, tag_id=tag_id, source=TagSource.AI_SUGGESTION)
        )
    session.flush()
