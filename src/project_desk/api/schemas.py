"""Request and response models of the API."""

from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from project_desk.als import LiveSetSnapshot
from project_desk.db.models import (
    ProjectStatus,
    ReleaseKind,
    TagCategory,
    TagSource,
    VersionSource,
)

NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
TagName = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=64)
]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Tags


class TagOut(_Out):
    id: int
    name: str
    category: TagCategory


class ProjectTagOut(TagOut):
    source: TagSource


class TagCreate(_In):
    name: TagName
    category: TagCategory = TagCategory.CUSTOM


class ProjectTagsUpdate(_In):
    tag_ids: list[int] = Field(max_length=100)


# Projects and versions


class ProjectSummary(_Out):
    id: int
    name: str
    folder: str
    status: ProjectStatus
    missing: bool
    last_saved_at: datetime | None
    tempo_bpm: float | None
    time_signature: str | None
    track_count: int | None
    file_size_bytes: int | None
    live_version: str | None
    version_count: int
    open_note_count: int
    tags: list[ProjectTagOut]


class VersionSummary(_Out):
    id: int
    saved_at: datetime
    source: VersionSource
    file_size_bytes: int
    tempo_bpm: float | None
    track_count: int
    #: Headline of a stored LLM change summary, if there is one.
    summary_headline: str | None = None


class VersionDetail(VersionSummary):
    project_id: int
    snapshot: LiveSetSnapshot


class NoteOut(_Out):
    id: int
    project_id: int
    text: str
    done: bool
    version_id: int | None
    created_at: datetime
    updated_at: datetime


class ReleaseRef(_Out):
    id: int
    title: str
    kind: ReleaseKind


class ProjectDetail(ProjectSummary):
    path: str
    latest_version: VersionDetail | None
    notes: list[NoteOut]
    releases: list[ReleaseRef]


class ProjectUpdate(_In):
    status: ProjectStatus


# Notes


class NoteCreate(_In):
    text: NoteText
    #: Link the note to a version; defaults to the latest version.
    version_id: int | None = None


class NoteUpdate(_In):
    text: NoteText | None = None
    done: bool | None = None


# Releases


class ReleaseTrackOut(_Out):
    position: int
    project: ProjectSummary


class ReleaseOut(_Out):
    id: int
    title: str
    kind: ReleaseKind
    planned_date: date | None
    created_at: datetime
    tracks: list[ReleaseTrackOut]


class ReleaseCreate(_In):
    title: Title
    kind: ReleaseKind
    planned_date: date | None = None


class ReleaseUpdate(_In):
    title: Title | None = None
    kind: ReleaseKind | None = None
    planned_date: date | None = None


class ReleaseTracksUpdate(_In):
    #: Project ids in track order.
    project_ids: list[int] = Field(max_length=100)


# Scan


class ScanResult(BaseModel):
    sets: int
    created: int
    updated: int
    failed: int
    marked_missing: int
