"""Database models. See docs/PLAN.md section 5 and docs/adr/0005."""

from datetime import date, datetime
from enum import StrEnum
from typing import Any, ClassVar

from sqlalchemy import JSON, ForeignKey, Index, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from project_desk.db.types import UTCDateTime, str_enum, utc_now

# Explicit constraint names keep Alembic migrations stable, including on SQLite.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {datetime: UTCDateTime()}


class ProjectStatus(StrEnum):
    IDEA = "idea"
    IN_PROGRESS = "in_progress"
    MIXING = "mixing"
    DONE = "done"


class VersionSource(StrEnum):
    SAVE = "save"
    BACKUP = "backup"


class TagCategory(StrEnum):
    GENRE = "genre"
    MOOD = "mood"
    CUSTOM = "custom"


class TagSource(StrEnum):
    MANUAL = "manual"
    AI_SUGGESTION = "ai_suggestion"


class ReleaseKind(StrEnum):
    SINGLE = "single"
    EP = "ep"
    ALBUM = "album"


class Project(Base):
    """One Live Set (``.als`` file)."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    #: Absolute, resolved path of the ``.als`` file.
    path: Mapped[str] = mapped_column(String(1024), unique=True)
    name: Mapped[str] = mapped_column(String(256))
    #: The folder containing the set (usually an Ableton project folder).
    folder: Mapped[str] = mapped_column(String(1024), index=True)
    status: Mapped[ProjectStatus] = mapped_column(
        str_enum(ProjectStatus), default=ProjectStatus.IN_PROGRESS
    )
    #: True when the file no longer exists. History, notes and tags are kept.
    missing: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    # Copied from the latest version for fast listing and filtering.
    last_saved_at: Mapped[datetime | None]
    tempo_bpm: Mapped[float | None]
    time_signature: Mapped[str | None] = mapped_column(String(8))
    track_count: Mapped[int | None]
    file_size_bytes: Mapped[int | None]
    live_version: Mapped[str | None] = mapped_column(String(64))

    versions: Mapped[list["ProjectVersion"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,  # the database cascades; never load every snapshot to delete
        order_by="ProjectVersion.saved_at",
    )
    notes: Mapped[list["Note"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Note.created_at",
    )
    tags: Mapped[list["ProjectTag"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )


class ProjectVersion(Base):
    """A parsed state of a set, from a save or from Ableton's ``Backup`` folder."""

    __tablename__ = "project_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "content_hash"),
        Index("ix_project_versions_project_saved", "project_id", "saved_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    content_hash: Mapped[str] = mapped_column(String(64))
    saved_at: Mapped[datetime]
    source: Mapped[VersionSource] = mapped_column(str_enum(VersionSource))
    file_size_bytes: Mapped[int]
    snapshot_schema_version: Mapped[int]
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(default=utc_now)

    project: Mapped[Project] = relationship(back_populates="versions")


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    done: Mapped[bool] = mapped_column(default=False)
    #: The version the note was written against ("noted at v14"), if any.
    version_id: Mapped[int | None] = mapped_column(
        ForeignKey("project_versions.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)

    project: Mapped[Project] = relationship(back_populates="notes")


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("category", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    category: Mapped[TagCategory] = mapped_column(str_enum(TagCategory))

    projects: Mapped[list["ProjectTag"]] = relationship(
        back_populates="tag", cascade="all, delete-orphan"
    )


class ProjectTag(Base):
    __tablename__ = "project_tags"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[int] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    #: Whether I added the tag or accepted an AI suggestion (phase 7 eval data).
    source: Mapped[TagSource] = mapped_column(str_enum(TagSource), default=TagSource.MANUAL)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    project: Mapped[Project] = relationship(back_populates="tags")
    tag: Mapped[Tag] = relationship(back_populates="projects")


class Release(Base):
    __tablename__ = "releases"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(256))
    kind: Mapped[ReleaseKind] = mapped_column(str_enum(ReleaseKind))
    planned_date: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    tracks: Mapped[list["ReleaseTrack"]] = relationship(
        back_populates="release",
        cascade="all, delete-orphan",
        order_by="ReleaseTrack.position",
    )


class ReleaseTrack(Base):
    __tablename__ = "release_tracks"

    release_id: Mapped[int] = mapped_column(
        ForeignKey("releases.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int]

    release: Mapped[Release] = relationship(back_populates="tracks")
    project: Mapped[Project] = relationship()


class LLMRunStatus(StrEnum):
    OK = "ok"
    FAILED_CHECK = "failed_check"  # answered, but the grounding check rejected it
    REFUSAL = "refusal"
    TRUNCATED = "truncated"
    ERROR = "error"  # API, network or parsing error


class LLMRun(Base):
    """One call to the LLM, kept for cost tracking, debugging and evals (ADR 0006)."""

    __tablename__ = "llm_runs"
    __table_args__ = (Index("ix_llm_runs_created", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    feature: Mapped[str] = mapped_column(String(64))
    #: The model requested; ``served_model`` differs after a server-side fallback.
    model: Mapped[str] = mapped_column(String(64))
    served_model: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(32))
    input_hash: Mapped[str] = mapped_column(String(64))
    input_text: Mapped[str] = mapped_column(Text)
    output_text: Mapped[str] = mapped_column(Text)
    status: Mapped[LLMRunStatus] = mapped_column(str_enum(LLMRunStatus))
    check_failures: Mapped[list[str]] = mapped_column(JSON, default=list)
    stop_reason: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cache_read_tokens: Mapped[int] = mapped_column(default=0)
    cache_write_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float | None]
    latency_ms: Mapped[int] = mapped_column(default=0)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ChangeSummary(Base):
    """An LLM summary of the changes from one version to the next that passed its checks.

    Template summaries are not stored; they are computed when requested.
    """

    __tablename__ = "change_summaries"
    __table_args__ = (
        UniqueConstraint("version_id", "previous_version_id", "prompt_version", "model"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("project_versions.id", ondelete="CASCADE"), index=True
    )
    previous_version_id: Mapped[int] = mapped_column(
        ForeignKey("project_versions.id", ondelete="CASCADE")
    )
    prompt_version: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    headline: Mapped[str] = mapped_column(Text)
    #: ``[{"text": ..., "change_ids": [...]}, ...]``
    points: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    llm_run_id: Mapped[int | None] = mapped_column(ForeignKey("llm_runs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
