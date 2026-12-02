"""Loading the changes between a version and the one saved before it."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.als import LiveSetSnapshot
from project_desk.changes.diff import Change, diff_snapshots
from project_desk.changes.template import template_summary
from project_desk.db.models import ProjectVersion


@dataclass
class ChangeView:
    version_id: int
    previous_version_id: int | None
    changes: list[Change]
    #: Grouped sentences written in code (one per kind of change).
    template: list[str]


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


def get_changes(factory: sessionmaker[Session], version_id: int) -> ChangeView | None:
    with factory() as session:
        version = session.get(ProjectVersion, version_id)
        if version is None:
            return None
        previous = previous_version(session, version)
        if previous is None:
            return ChangeView(version_id, None, [], [])
        changes = diff_snapshots(
            LiveSetSnapshot.model_validate(previous.snapshot),
            LiveSetSnapshot.model_validate(version.snapshot),
        )
        return ChangeView(version_id, previous.id, changes, template_summary(changes))
