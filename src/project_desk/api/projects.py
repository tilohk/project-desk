"""Projects, versions and scanning."""

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import or_, select

from project_desk.api import queries
from project_desk.api.deps import ImporterDep, SessionDep, not_found
from project_desk.api.schemas import (
    NoteOut,
    ProjectDetail,
    ProjectSummary,
    ProjectTagsUpdate,
    ProjectUpdate,
    ReleaseRef,
    ScanResult,
    VersionDetail,
    VersionSummary,
)
from project_desk.db.models import (
    Project,
    ProjectStatus,
    ProjectTag,
    ProjectVersion,
    Release,
    ReleaseTrack,
    Tag,
    TagSource,
)
from project_desk.importer import ImportStatus

router = APIRouter(tags=["projects"])


@router.get("/projects")
def list_projects(
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: ProjectStatus | None = None,
    tag_id: int | None = None,
    include_missing: bool = False,
) -> list[ProjectSummary]:
    query = queries.project_query().order_by(Project.last_saved_at.desc().nulls_last())
    if q:
        pattern = f"%{q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
        query = query.where(
            or_(
                Project.name.ilike(pattern, escape="\\"), Project.folder.ilike(pattern, escape="\\")
            )
        )
    if status is not None:
        query = query.where(Project.status == status)
    if tag_id is not None:
        query = query.where(Project.tags.any(ProjectTag.tag_id == tag_id))
    if not include_missing:
        query = query.where(Project.missing.is_(False))
    return queries.summaries(session, session.scalars(query).all())


@router.get("/projects/{project_id}")
def get_project(project_id: int, session: SessionDep) -> ProjectDetail:
    project = session.scalars(queries.project_query().where(Project.id == project_id)).one_or_none()
    if project is None:
        raise not_found("project")
    [summary] = queries.summaries(session, [project])
    latest = queries.latest_version(session, project_id)
    releases = session.scalars(
        select(Release)
        .join(ReleaseTrack)
        .where(ReleaseTrack.project_id == project_id)
        .order_by(Release.title)
    ).all()
    return ProjectDetail(
        **summary.model_dump(),
        path=project.path,
        latest_version=None if latest is None else queries.version_detail(latest),
        notes=[NoteOut.model_validate(note) for note in reversed(project.notes)],
        releases=[ReleaseRef.model_validate(release) for release in releases],
    )


@router.patch("/projects/{project_id}")
def update_project(project_id: int, update: ProjectUpdate, session: SessionDep) -> ProjectSummary:
    project = session.get(Project, project_id)
    if project is None:
        raise not_found("project")
    project.status = update.status
    session.flush()
    return queries.summaries(session, [project])[0]


@router.put("/projects/{project_id}/tags")
def set_project_tags(
    project_id: int, update: ProjectTagsUpdate, session: SessionDep
) -> ProjectSummary:
    project = session.scalars(queries.project_query().where(Project.id == project_id)).one_or_none()
    if project is None:
        raise not_found("project")
    wanted = set(update.tag_ids)
    found = set(session.scalars(select(Tag.id).where(Tag.id.in_(wanted))))
    if found != wanted:
        raise not_found(f"tag {sorted(wanted - found)[0]}")
    project.tags = [link for link in project.tags if link.tag_id in wanted]
    current = {link.tag_id for link in project.tags}
    for tag_id in sorted(wanted - current):
        project.tags.append(ProjectTag(tag_id=tag_id, source=TagSource.MANUAL))
    session.flush()
    session.expire(project, ["tags"])
    project = session.scalars(queries.project_query().where(Project.id == project_id)).one()
    return queries.summaries(session, [project])[0]


@router.get("/projects/{project_id}/versions")
def list_versions(project_id: int, session: SessionDep) -> list[VersionSummary]:
    if session.get(Project, project_id) is None:
        raise not_found("project")
    return queries.version_summaries(session, project_id)


@router.get("/versions/{version_id}")
def get_version(version_id: int, session: SessionDep) -> VersionDetail:
    version = session.get(ProjectVersion, version_id)
    if version is None:
        raise not_found("version")
    return queries.version_detail(version)


@router.post("/scan")
async def scan(importer: ImporterDep) -> ScanResult:
    summary = await run_in_threadpool(importer.scan)
    return ScanResult(
        sets=len(summary.results),
        created=summary.count(ImportStatus.CREATED),
        updated=summary.count(ImportStatus.UPDATED),
        failed=summary.count(ImportStatus.FAILED),
        marked_missing=summary.marked_missing,
    )
