"""Read queries shared by the routers. Snapshots are only loaded where they are needed."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from project_desk.als import LiveSetSnapshot
from project_desk.api.schemas import (
    ProjectSummary,
    ProjectTagOut,
    VersionDetail,
    VersionSummary,
)
from project_desk.db.models import ChangeSummary, Note, Project, ProjectTag, ProjectVersion

_TEMPO = ProjectVersion.snapshot["tempo_bpm"].as_float()
_TRACK_COUNT = func.json_array_length(ProjectVersion.snapshot["tracks"])


def version_summaries(session: Session, project_id: int) -> list[VersionSummary]:
    rows = session.execute(
        select(
            ProjectVersion.id,
            ProjectVersion.saved_at,
            ProjectVersion.source,
            ProjectVersion.file_size_bytes,
            _TEMPO.label("tempo_bpm"),
            _TRACK_COUNT.label("track_count"),
        )
        .where(ProjectVersion.project_id == project_id)
        .order_by(ProjectVersion.saved_at.desc())
    )
    summaries = [VersionSummary.model_validate(row, from_attributes=True) for row in rows]
    headlines = dict(
        session.execute(
            select(ChangeSummary.version_id, ChangeSummary.headline)
            .where(ChangeSummary.version_id.in_([v.id for v in summaries]))
            .order_by(ChangeSummary.created_at)
        ).all()
    )
    for version in summaries:
        version.summary_headline = headlines.get(version.id)
    return summaries


def version_detail(version: ProjectVersion) -> VersionDetail:
    snapshot = LiveSetSnapshot.model_validate(version.snapshot)
    return VersionDetail(
        id=version.id,
        project_id=version.project_id,
        saved_at=version.saved_at,
        source=version.source,
        file_size_bytes=version.file_size_bytes,
        tempo_bpm=snapshot.tempo_bpm,
        track_count=len(snapshot.tracks),
        snapshot=snapshot,
    )


def latest_version(session: Session, project_id: int) -> ProjectVersion | None:
    return session.scalars(
        select(ProjectVersion)
        .where(ProjectVersion.project_id == project_id)
        .order_by(ProjectVersion.saved_at.desc(), ProjectVersion.id.desc())
        .limit(1)
    ).first()


def project_query() -> Select[Project]:
    return select(Project).options(selectinload(Project.tags).selectinload(ProjectTag.tag))


def summaries(session: Session, projects: Sequence[Project]) -> list[ProjectSummary]:
    ids = [project.id for project in projects]
    version_counts = _counts(session, ProjectVersion.project_id, ids)
    open_notes = _counts(session, Note.project_id, ids, Note.done.is_(False))
    return [
        summary(project, version_counts.get(project.id, 0), open_notes.get(project.id, 0))
        for project in projects
    ]


def summary(project: Project, version_count: int, open_note_count: int) -> ProjectSummary:
    tags = sorted(
        (
            ProjectTagOut(
                id=link.tag.id, name=link.tag.name, category=link.tag.category, source=link.source
            )
            for link in project.tags
        ),
        key=lambda tag: (tag.category, tag.name),
    )
    return ProjectSummary(
        id=project.id,
        name=project.name,
        folder=project.folder,
        status=project.status,
        missing=project.missing,
        last_saved_at=project.last_saved_at,
        tempo_bpm=project.tempo_bpm,
        time_signature=project.time_signature,
        track_count=project.track_count,
        file_size_bytes=project.file_size_bytes,
        live_version=project.live_version,
        version_count=version_count,
        open_note_count=open_note_count,
        tags=tags,
    )


def _counts(session: Session, column: Any, ids: list[int], *conditions: Any) -> dict[int, int]:
    if not ids:
        return {}
    rows = session.execute(
        select(column, func.count()).where(column.in_(ids), *conditions).group_by(column)
    )
    return {row[0]: row[1] for row in rows}
