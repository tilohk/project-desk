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


class TagDecision(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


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
    #: Whether I added the tag or accepted an AI suggestion (phase 8 eval data).
    source: Mapped[TagSource] = mapped_column(str_enum(TagSource), default=TagSource.MANUAL)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    project: Mapped[Project] = relationship(back_populates="tags")
    tag: Mapped[Tag] = relationship(back_populates="projects")


class TagSuggestionDecision(Base):
    """My answer to a tag suggestion (PLAN §6.3, ADR 0014).

    A rejected tag is not suggested for the project again. The decisions are the history the
    suggestions are scored on: precision is accepted / (accepted + rejected).
    """

    __tablename__ = "tag_suggestion_decisions"
    __table_args__ = (UniqueConstraint("project_id", "tag_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), index=True)
    decision: Mapped[TagDecision] = mapped_column(str_enum(TagDecision))
    #: The suggestion's lift when I answered (share of similar projects minus share overall).
    score: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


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
    TRUNCATED = "truncated"
    ERROR = "error"  # model server, network or parsing error


class LLMRun(Base):
    """One call to the local LLM, kept for debugging and evals (ADR 0006, 0007)."""

    __tablename__ = "llm_runs"
    __table_args__ = (Index("ix_llm_runs_created", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    feature: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(64))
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
    latency_ms: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class RecordingAssignment(StrEnum):
    AUTO = "auto"  # matched to the project saved most recently before the take
    MANUAL = "manual"  # I picked the project
    UNASSIGNED = "unassigned"  # no project saved in the matching window, nothing guessed
    REFERENCE = "reference"  # a reference track, not a take of my project


class AnalysisStatus(StrEnum):
    DONE = "done"
    FAILED = "failed"


class Recording(Base):
    """A take from audio_monitor's inbox (ADR 0010, 0011). The audio stays in the inbox."""

    __tablename__ = "recordings"
    __table_args__ = (Index("ix_recordings_started", "started_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    take_id: Mapped[str] = mapped_column(String(36), unique=True)
    audio_path: Mapped[str] = mapped_column(String(1024), unique=True)
    started_at: Mapped[datetime]
    duration_s: Mapped[float]
    sample_rate: Mapped[int]
    dropped_frames: Mapped[int]
    source: Mapped[str] = mapped_column(String(16))
    app_version: Mapped[str] = mapped_column(String(32))
    #: audio_monitor's own numbers while recording (display only, from the sidecar).
    live_metrics: Mapped[dict[str, Any]] = mapped_column(JSON)

    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    #: The project's version at recording time.
    version_id: Mapped[int | None] = mapped_column(
        ForeignKey("project_versions.id", ondelete="SET NULL")
    )
    assignment: Mapped[RecordingAssignment] = mapped_column(str_enum(RecordingAssignment))

    analysis_status: Mapped[AnalysisStatus] = mapped_column(str_enum(AnalysisStatus))
    analysis_error: Mapped[str | None] = mapped_column(Text)
    #: ``AudioMeasurements``; issues are computed from it on read.
    measurements: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(default=utc_now)

    project: Mapped[Project | None] = relationship()


class ReferenceTrack(Base):
    """A reference I chose for a genre. Only its measurements are kept, never its audio."""

    __tablename__ = "reference_tracks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(256))
    #: Matched against the project's genre tags, case-insensitive (stored lower case).
    genre: Mapped[str] = mapped_column(String(64), index=True)
    recording_id: Mapped[int | None] = mapped_column(
        ForeignKey("recordings.id", ondelete="SET NULL")
    )
    measurements: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class SuppressionRule(Base):
    """An issue I accepted as an artistic choice (PLAN §6.8, ADR 0012).

    Matches issues by rule and target in one project, or in every project. Matching issues are
    removed in code before anything is reported, unless a later measurement is clearly worse than
    the one I accepted.
    """

    __tablename__ = "suppression_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    #: ``None``: the rule applies to every project.
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    #: The issue type (``Issue.rule``).
    rule: Mapped[str] = mapped_column(String(64))
    #: ``Issue.target_id`` (a band, "main", a track id); ``None`` matches every target.
    target_id: Mapped[str | None] = mapped_column(String(1024))
    #: ``Issue.target`` when the rule was made, for display only.
    target: Mapped[str | None] = mapped_column(String(256))
    #: The measured value I accepted, and its unit. ``None`` for issues without a number.
    accepted_value: Mapped[float | None]
    unit: Mapped[str | None] = mapped_column(String(32))
    #: How much worse a later value may be before the issue comes back; ``None``: the default
    #: for the issue type.
    tolerance: Mapped[float | None]
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
