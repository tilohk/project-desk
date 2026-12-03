"""Recorded takes, their analysis and the reference tracks (ADR 0011).

Measurements are stored; issues are computed here on every read from the measurements, the
thresholds and the references for the project's genres.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from project_desk.analysis.models import AudioMeasurements
from project_desk.analysis.rules import (
    AUDIO_RULES,
    AudioContext,
    ReferenceProfile,
    run_audio_rules,
)
from project_desk.api.checks import RuleOut
from project_desk.api.deps import SessionDep, not_found
from project_desk.checks import Issue, Severity
from project_desk.db.models import (
    AnalysisStatus,
    Project,
    ProjectVersion,
    Recording,
    RecordingAssignment,
    ReferenceTrack,
)
from project_desk.recordings import assign, make_reference, project_genres, reference_profile

router = APIRouter(tags=["recordings"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Genre = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=64)
]


class RecordingOut(BaseModel):
    id: int
    started_at: datetime
    duration_s: float
    dropped_frames: int
    source: str
    file_name: str
    project_id: int | None
    project_name: str | None
    version_id: int | None
    version_saved_at: datetime | None
    assignment: RecordingAssignment
    analysis_status: AnalysisStatus
    analysis_error: str | None
    integrated_lufs: float | None
    true_peak_dbtp: float | None
    clipped_samples: int | None
    issue_counts: dict[Severity, int]


class ReferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    genre: str
    recording_id: int | None
    created_at: datetime
    integrated_lufs: float | None
    bands_db: dict[str, float] | None


class ReferenceProfileOut(BaseModel):
    genres: list[str]
    count: int
    bands_db: dict[str, float]


class RecordingDetail(RecordingOut):
    live_metrics: dict[str, object]
    measurements: AudioMeasurements | None
    issues: list[Issue]
    #: The project's genre tags, and the references found for them (``None``: no comparison).
    genres: list[str]
    reference: ReferenceProfileOut | None
    rules: list[RuleOut]


class AssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: int | None


class ReferenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    genre: Genre


class _Profiles:
    """Reference profiles per project, looked up once per request."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._cache: dict[int, tuple[list[str], ReferenceProfile | None]] = {}

    def get(self, project_id: int | None) -> tuple[list[str], ReferenceProfile | None]:
        if project_id is None:
            return [], None
        if project_id not in self._cache:
            genres = project_genres(self._session, project_id)
            self._cache[project_id] = (genres, reference_profile(self._session, genres))
        return self._cache[project_id]


def _measurements(recording: Recording) -> AudioMeasurements | None:
    if recording.measurements is None:
        return None
    return AudioMeasurements.model_validate(recording.measurements)


def _issues(measurements: AudioMeasurements | None, ref: ReferenceProfile | None) -> list[Issue]:
    if measurements is None:
        return []
    return run_audio_rules(AudioContext(measurements=measurements, reference=ref))


def _saved_at(session: Session, version_ids: set[int]) -> dict[int, datetime]:
    """Save times of versions, without loading their snapshots."""
    if not version_ids:
        return {}
    rows = session.execute(
        select(ProjectVersion.id, ProjectVersion.saved_at).where(ProjectVersion.id.in_(version_ids))
    )
    return {row.id: row.saved_at for row in rows}


def _summary(
    recording: Recording,
    measurements: AudioMeasurements | None,
    issues: list[Issue],
    version_saved_at: datetime | None,
) -> RecordingOut:
    counts = dict.fromkeys(Severity, 0)
    for issue in issues:
        counts[issue.severity] += 1
    return RecordingOut(
        id=recording.id,
        started_at=recording.started_at,
        duration_s=recording.duration_s,
        dropped_frames=recording.dropped_frames,
        source=recording.source,
        file_name=recording.audio_path.rsplit("/", 1)[-1],
        project_id=recording.project_id,
        project_name=recording.project.name if recording.project else None,
        version_id=recording.version_id,
        version_saved_at=version_saved_at,
        assignment=recording.assignment,
        analysis_status=recording.analysis_status,
        analysis_error=recording.analysis_error,
        integrated_lufs=measurements.integrated_lufs if measurements else None,
        true_peak_dbtp=measurements.true_peak_dbtp if measurements else None,
        clipped_samples=measurements.clipped_samples if measurements else None,
        issue_counts=counts,
    )


def _detail(session: Session, recording: Recording) -> RecordingDetail:
    genres, profile = _Profiles(session).get(recording.project_id)
    measurements = _measurements(recording)
    issues = _issues(measurements, profile)
    ids = set() if recording.version_id is None else {recording.version_id}
    saved_at = _saved_at(session, ids).get(recording.version_id or 0)
    return RecordingDetail(
        **_summary(recording, measurements, issues, saved_at).model_dump(),
        live_metrics=recording.live_metrics,
        measurements=measurements,
        issues=issues,
        genres=genres,
        reference=None
        if profile is None
        else ReferenceProfileOut(
            genres=list(profile.genres), count=profile.count, bands_db=profile.bands_db
        ),
        rules=[
            RuleOut(id=r.id, severity=r.severity, title=r.title, description=r.description)
            for r in AUDIO_RULES
        ],
    )


@router.get("/recordings")
def list_recordings(
    session: SessionDep,
    project_id: int | None = None,
    assignment: RecordingAssignment | None = None,
) -> list[RecordingOut]:
    """Takes, newest first. Filter by project, or by assignment (e.g. ``unassigned``)."""
    query = select(Recording).order_by(Recording.started_at.desc()).limit(500)
    if project_id is not None:
        query = query.where(Recording.project_id == project_id)
    if assignment is not None:
        query = query.where(Recording.assignment == assignment)
    recordings = list(session.scalars(query))
    saved_at = _saved_at(session, {r.version_id for r in recordings if r.version_id is not None})
    profiles = _Profiles(session)
    out = []
    for recording in recordings:
        measurements = _measurements(recording)
        issues = _issues(measurements, profiles.get(recording.project_id)[1])
        version_time = None if recording.version_id is None else saved_at.get(recording.version_id)
        out.append(_summary(recording, measurements, issues, version_time))
    return out


def _get(session: Session, recording_id: int) -> Recording:
    recording = session.get(Recording, recording_id)
    if recording is None:
        raise not_found("recording")
    return recording


@router.get("/recordings/{recording_id}")
def get_recording(recording_id: int, session: SessionDep) -> RecordingDetail:
    return _detail(session, _get(session, recording_id))


@router.patch("/recordings/{recording_id}")
def assign_recording(recording_id: int, body: AssignIn, session: SessionDep) -> RecordingDetail:
    """Assign a take to a project by hand, or unassign it (``project_id: null``)."""
    recording = _get(session, recording_id)
    project = None
    if body.project_id is not None:
        project = session.get(Project, body.project_id)
        if project is None:
            raise not_found("project")
    if recording.assignment is RecordingAssignment.REFERENCE:
        raise HTTPException(status_code=409, detail="recording is a reference; delete it first")
    assign(session, recording, project)
    session.flush()
    session.refresh(recording)
    return _detail(session, recording)


def _reference_out(reference: ReferenceTrack) -> ReferenceOut:
    m = AudioMeasurements.model_validate(reference.measurements)
    return ReferenceOut(
        id=reference.id,
        name=reference.name,
        genre=reference.genre,
        recording_id=reference.recording_id,
        created_at=reference.created_at,
        integrated_lufs=m.integrated_lufs,
        bands_db=m.bands_db,
    )


@router.post("/recordings/{recording_id}/reference", status_code=201)
def create_reference(recording_id: int, body: ReferenceIn, session: SessionDep) -> ReferenceOut:
    """Keep this take's measurements as a reference track for a genre."""
    recording = _get(session, recording_id)
    measurements = _measurements(recording)
    if measurements is None or measurements.bands_db is None:
        raise HTTPException(status_code=409, detail="recording has no spectrum to compare with")
    if recording.assignment is RecordingAssignment.REFERENCE:
        raise HTTPException(status_code=409, detail="recording is already a reference")
    return _reference_out(make_reference(session, recording, body.name, body.genre))


@router.get("/references")
def list_references(session: SessionDep) -> list[ReferenceOut]:
    references = session.scalars(
        select(ReferenceTrack).order_by(ReferenceTrack.genre, ReferenceTrack.name)
    )
    return [_reference_out(reference) for reference in references]


@router.delete("/references/{reference_id}", status_code=204)
def delete_reference(reference_id: int, session: SessionDep) -> Response:
    """Delete a reference. Its take, if still registered, becomes an unassigned take again."""
    reference = session.get(ReferenceTrack, reference_id)
    if reference is None:
        raise not_found("reference")
    if reference.recording_id is not None:
        recording = session.get(Recording, reference.recording_id)
        if recording is not None and recording.assignment is RecordingAssignment.REFERENCE:
            assign(session, recording, None)
    session.delete(reference)
    return Response(status_code=204)
