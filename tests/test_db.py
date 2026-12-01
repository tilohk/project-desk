from datetime import UTC, datetime, timedelta, timezone

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session, sessionmaker

from project_desk.db.models import (
    Base,
    Note,
    Project,
    ProjectTag,
    ProjectVersion,
    Release,
    ReleaseKind,
    ReleaseTrack,
    Tag,
    TagCategory,
    VersionSource,
)
from project_desk.db.session import migrate, transaction


def make_project(name: str = "song") -> Project:
    return Project(path=f"/music/{name}.als", name=name, folder="/music")


def make_version(project: Project, content_hash: str = "a" * 64) -> ProjectVersion:
    version = ProjectVersion(
        content_hash=content_hash,
        saved_at=datetime(2026, 11, 30, 22, 0, tzinfo=UTC),
        source=VersionSource.SAVE,
        file_size_bytes=100,
        snapshot_schema_version=1,
        snapshot={"tracks": []},
    )
    project.versions.append(version)
    return version


def test_migrations_match_the_models(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "render_as_batch": True}
        )
        differences = compare_metadata(context, Base.metadata)

    assert differences == []


def test_migrate_is_idempotent(engine: Engine) -> None:
    migrate(engine)  # already at head from the fixture


def test_foreign_keys_are_enforced(session: Session) -> None:
    session.add(Note(project_id=999, text="orphan"))

    with pytest.raises(IntegrityError):
        session.flush()


def test_deleting_a_project_deletes_its_history(session: Session) -> None:
    project = make_project()
    tag = Tag(name="dub", category=TagCategory.GENRE)
    release = Release(title="EP 1", kind=ReleaseKind.EP)
    session.add_all([project, tag, release])
    make_version(project)
    project.notes.append(Note(text="fix the low end"))
    project.tags.append(ProjectTag(tag=tag))
    release.tracks.append(ReleaseTrack(project=project, position=1))
    session.commit()

    session.delete(project)
    session.commit()

    assert session.scalars(select(ProjectVersion)).all() == []
    assert session.scalars(select(Note)).all() == []
    assert session.scalars(select(ProjectTag)).all() == []
    assert session.scalars(select(ReleaseTrack)).all() == []
    assert session.scalars(select(Tag)).one().name == "dub"  # tags themselves stay


def test_same_content_is_stored_once_per_project(session: Session) -> None:
    project = make_project()
    session.add(project)
    make_version(project)
    make_version(project)

    with pytest.raises(IntegrityError):
        session.flush()


def test_tag_names_are_unique_per_category(session: Session) -> None:
    session.add_all(
        [
            Tag(name="dark", category=TagCategory.MOOD),
            Tag(name="dark", category=TagCategory.GENRE),
        ]
    )
    session.flush()
    session.add(Tag(name="dark", category=TagCategory.MOOD))

    with pytest.raises(IntegrityError):
        session.flush()


def test_datetimes_round_trip_as_utc(session: Session) -> None:
    project = make_project()
    berlin = timezone(timedelta(hours=1))
    project.last_saved_at = datetime(2026, 12, 1, 21, 30, tzinfo=berlin)
    session.add(project)
    session.commit()
    session.expire_all()

    stored = session.scalars(select(Project)).one().last_saved_at

    assert stored == datetime(2026, 12, 1, 20, 30, tzinfo=UTC)
    assert stored is not None
    assert stored.tzinfo == UTC


def test_naive_datetimes_are_rejected(session: Session) -> None:
    project = make_project()
    project.last_saved_at = datetime(2026, 12, 1, 21, 30)  # noqa: DTZ001 (testing naive input)
    session.add(project)

    with pytest.raises(StatementError, match="naive datetime"):
        session.flush()


def test_invalid_enum_values_are_rejected(session: Session) -> None:
    session.add(make_project())
    session.flush()

    with pytest.raises(IntegrityError):
        session.execute(text("UPDATE projects SET status = 'unknown'"))


def test_transaction_rolls_back_on_error(session_factory: sessionmaker[Session]) -> None:
    def add_then_fail() -> None:
        with transaction(session_factory) as session:
            session.add(make_project())
            session.flush()
            raise RuntimeError

    with pytest.raises(RuntimeError):
        add_then_fail()

    with session_factory() as session:
        assert session.scalars(select(Project)).all() == []
