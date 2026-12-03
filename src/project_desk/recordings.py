"""Registers takes from audio_monitor's inbox, measures them and matches them to projects.

Like the set importer, this is the only place that creates recordings, so the inbox checks
below apply to every take (threat model T3, T7; ADR 0010, 0011).
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.analysis.measure import measure_take
from project_desk.analysis.models import AudioMeasurements
from project_desk.analysis.rules import ReferenceProfile
from project_desk.db.models import (
    AnalysisStatus,
    Project,
    ProjectTag,
    ProjectVersion,
    Recording,
    RecordingAssignment,
    ReferenceTrack,
    Tag,
    TagCategory,
)
from project_desk.db.session import transaction
from project_desk.takes.check import Take, TakeError, check_take

logger = logging.getLogger(__name__)

TAKE_SIDECAR = re.compile(r"^take-\d{4}-\d{2}-\d{2}T\d{6}Z(-\d{1,3})?\.json$")


class IngestStatus(StrEnum):
    CREATED = "created"
    UNCHANGED = "unchanged"  # already registered
    REJECTED = "rejected"  # not a take sidecar directly in the inbox
    INVALID = "invalid"  # the take breaks the contract (sidecar or WAV)


@dataclass(frozen=True)
class IngestResult:
    status: IngestStatus
    path: Path
    message: str = ""
    recording_id: int | None = None


def is_take_sidecar(path: Path) -> bool:
    return bool(TAKE_SIDECAR.match(path.name))


def match_version(session: Session, take: Take, window: timedelta) -> ProjectVersion | None:
    """The version saved most recently before the take started, within ``window`` (PLAN §6.6).

    Versions, not the project's last save, so a save after the take does not hide the match.
    """
    started = take.sidecar.started_at
    return session.scalars(
        select(ProjectVersion)
        .join(Project)
        .where(
            Project.missing.is_(False),
            ProjectVersion.saved_at <= started,
            ProjectVersion.saved_at >= started - window,
        )
        .order_by(ProjectVersion.saved_at.desc(), ProjectVersion.id.desc())
        .limit(1)
    ).first()


class RecordingImporter:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        inbox: Path,
        match_window: timedelta,
        *,
        measure: Callable[[Path], AudioMeasurements] = measure_take,
    ) -> None:
        self._factory = session_factory
        self._inbox = inbox.expanduser().resolve()
        self._window = match_window
        self._measure = measure

    @property
    def inbox(self) -> Path:
        return self._inbox

    def scan(self) -> list[IngestResult]:
        """Register every take in the inbox that is not registered yet."""
        if not self._inbox.is_dir():
            return []
        return [
            self.ingest(path) for path in sorted(self._inbox.iterdir()) if is_take_sidecar(path)
        ]

    def ingest(self, path: Path) -> IngestResult:
        if not is_take_sidecar(path) or path.parent.resolve() != self._inbox:
            return IngestResult(IngestStatus.REJECTED, path, "not a take sidecar in the inbox")
        try:
            take = check_take(path)
        except TakeError as error:
            logger.warning("rejected take %s: %s", path.name, error)
            return IngestResult(IngestStatus.INVALID, path, str(error))

        with self._factory() as session:
            known = session.scalar(
                select(Recording.id).where(
                    (Recording.take_id == str(take.sidecar.take_id))
                    | (Recording.audio_path == str(take.audio_path))
                )
            )
        if known is not None:
            return IngestResult(IngestStatus.UNCHANGED, path, recording_id=known)

        # Measuring reads the whole take (seconds for a long one): outside any transaction.
        measurements: AudioMeasurements | None = None
        error_text: str | None = None
        try:
            measurements = self._measure(take.audio_path)
        except Exception as error:  # a broken file must not stop the inbox
            logger.exception("analysis failed for %s", take.audio_path.name)
            error_text = f"{type(error).__name__}: {error}"[:500]

        sidecar = take.sidecar
        with transaction(self._factory) as session:
            version = match_version(session, take, self._window)
            recording = Recording(
                take_id=str(sidecar.take_id),
                audio_path=str(take.audio_path),
                started_at=sidecar.started_at,
                duration_s=sidecar.duration_s,
                sample_rate=sidecar.sample_rate,
                dropped_frames=sidecar.dropped_frames,
                source=sidecar.source,
                app_version=sidecar.app_version,
                live_metrics=sidecar.live_metrics.model_dump(mode="json"),
                project_id=None if version is None else version.project_id,
                version_id=None if version is None else version.id,
                assignment=(
                    RecordingAssignment.UNASSIGNED if version is None else RecordingAssignment.AUTO
                ),
                analysis_status=(
                    AnalysisStatus.FAILED if measurements is None else AnalysisStatus.DONE
                ),
                analysis_error=error_text,
                measurements=None if measurements is None else measurements.model_dump(mode="json"),
            )
            session.add(recording)
            session.flush()
            recording_id = recording.id
        logger.info(
            "registered take %s (%s)",
            path.name,
            "unassigned" if version is None else f"project {version.project_id}",
        )
        return IngestResult(IngestStatus.CREATED, path, recording_id=recording_id)


def assign(session: Session, recording: Recording, project: Project | None) -> None:
    """Assign a recording by hand. The version is the project's latest save before the take."""
    if project is None:
        recording.project_id = None
        recording.version_id = None
        recording.assignment = RecordingAssignment.UNASSIGNED
        return
    version = session.scalars(
        select(ProjectVersion)
        .where(
            ProjectVersion.project_id == project.id,
            ProjectVersion.saved_at <= recording.started_at,
        )
        .order_by(ProjectVersion.saved_at.desc(), ProjectVersion.id.desc())
        .limit(1)
    ).first()
    recording.project_id = project.id
    recording.version_id = None if version is None else version.id
    recording.assignment = RecordingAssignment.MANUAL


def make_reference(session: Session, recording: Recording, name: str, genre: str) -> ReferenceTrack:
    """Keep a recording's measurements as a reference for ``genre``. The take leaves its project."""
    if recording.measurements is None:
        msg = "the recording has no measurements"
        raise ValueError(msg)
    reference = ReferenceTrack(
        name=name.strip(),
        genre=genre.strip().lower(),
        recording_id=recording.id,
        measurements=recording.measurements,
    )
    session.add(reference)
    recording.project_id = None
    recording.version_id = None
    recording.assignment = RecordingAssignment.REFERENCE
    session.flush()
    return reference


def project_genres(session: Session, project_id: int) -> list[str]:
    names = session.scalars(
        select(func.lower(Tag.name))
        .join(ProjectTag)
        .where(ProjectTag.project_id == project_id, Tag.category == TagCategory.GENRE)
        .order_by(func.lower(Tag.name))
    )
    return list(dict.fromkeys(names))


def reference_profile(session: Session, genres: list[str]) -> ReferenceProfile | None:
    """The mean band levels of the references for these genres, or ``None`` without any."""
    if not genres:
        return None
    references = session.scalars(select(ReferenceTrack).where(ReferenceTrack.genre.in_(genres)))
    band_sets = [
        bands
        for ref in references
        if (bands := AudioMeasurements.model_validate(ref.measurements).bands_db) is not None
    ]
    if not band_sets:
        return None
    names = band_sets[0].keys()
    mean = {name: round(sum(b[name] for b in band_sets) / len(band_sets), 2) for name in names}
    return ReferenceProfile(genres=tuple(genres), count=len(band_sets), bands_db=mean)
