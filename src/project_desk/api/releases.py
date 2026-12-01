"""Releases (single, EP, album) and their track order."""

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from project_desk.api import queries
from project_desk.api.deps import SessionDep, not_found
from project_desk.api.schemas import (
    ReleaseCreate,
    ReleaseOut,
    ReleaseTrackOut,
    ReleaseTracksUpdate,
    ReleaseUpdate,
)
from project_desk.db.models import Project, ProjectTag, Release, ReleaseTrack

router = APIRouter(tags=["releases"])


def _load(session: Session, release_id: int) -> Release | None:
    return session.scalars(
        select(Release)
        .where(Release.id == release_id)
        .options(
            selectinload(Release.tracks)
            .selectinload(ReleaseTrack.project)
            .selectinload(Project.tags)
            .selectinload(ProjectTag.tag)
        )
    ).one_or_none()


def _out(session: Session, release: Release) -> ReleaseOut:
    projects = [track.project for track in release.tracks]
    summaries = queries.summaries(session, projects)
    return ReleaseOut(
        id=release.id,
        title=release.title,
        kind=release.kind,
        planned_date=release.planned_date,
        created_at=release.created_at,
        tracks=[
            ReleaseTrackOut(position=track.position, project=summary)
            for track, summary in zip(release.tracks, summaries, strict=True)
        ],
    )


@router.get("/releases")
def list_releases(session: SessionDep) -> list[ReleaseOut]:
    ids = session.scalars(
        select(Release.id).order_by(Release.planned_date.desc().nulls_first(), Release.title)
    ).all()
    releases = [_load(session, release_id) for release_id in ids]
    return [_out(session, release) for release in releases if release is not None]


@router.post("/releases", status_code=201)
def create_release(body: ReleaseCreate, session: SessionDep) -> ReleaseOut:
    release = Release(title=body.title, kind=body.kind, planned_date=body.planned_date)
    session.add(release)
    session.flush()
    return _out(session, release)


@router.get("/releases/{release_id}")
def get_release(release_id: int, session: SessionDep) -> ReleaseOut:
    release = _load(session, release_id)
    if release is None:
        raise not_found("release")
    return _out(session, release)


@router.patch("/releases/{release_id}")
def update_release(release_id: int, body: ReleaseUpdate, session: SessionDep) -> ReleaseOut:
    release = _load(session, release_id)
    if release is None:
        raise not_found("release")
    changes = body.model_dump(exclude_unset=True)
    for name, value in changes.items():
        if value is None and name != "planned_date":
            continue  # title and kind cannot be cleared
        setattr(release, name, value)
    session.flush()
    return _out(session, release)


@router.put("/releases/{release_id}/tracks")
def set_release_tracks(
    release_id: int, body: ReleaseTracksUpdate, session: SessionDep
) -> ReleaseOut:
    release = _load(session, release_id)
    if release is None:
        raise not_found("release")
    if len(set(body.project_ids)) != len(body.project_ids):
        raise HTTPException(status_code=422, detail="a project can appear only once")
    found = set(session.scalars(select(Project.id).where(Project.id.in_(body.project_ids))))
    missing = [pid for pid in body.project_ids if pid not in found]
    if missing:
        raise not_found(f"project {missing[0]}")
    release.tracks.clear()
    session.flush()
    for position, project_id in enumerate(body.project_ids, start=1):
        release.tracks.append(ReleaseTrack(project_id=project_id, position=position))
    session.flush()
    session.expire(release)
    reloaded = _load(session, release_id)
    assert reloaded is not None  # noqa: S101 (just written in this transaction)
    return _out(session, reloaded)


@router.delete("/releases/{release_id}", status_code=204)
def delete_release(release_id: int, session: SessionDep) -> Response:
    release = session.get(Release, release_id)
    if release is None:
        raise not_found("release")
    session.delete(release)
    return Response(status_code=204)
