"""Inbox ingest, matching takes to projects, the inbox watcher and the recordings API."""

import hashlib
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.analysis.models import AudioMeasurements
from project_desk.app import create_app
from project_desk.config import Settings
from project_desk.db.models import (
    AnalysisStatus,
    Project,
    ProjectTag,
    ProjectVersion,
    Recording,
    RecordingAssignment,
    Tag,
    TagCategory,
    VersionSource,
)
from project_desk.recordings import (
    IngestStatus,
    RecordingImporter,
    assign,
    is_take_sidecar,
)
from project_desk.watcher import InboxWatcher
from tests.synthetic_audio import band_boost, noise, seconds, write_take
from tests.test_watcher import wait_for

TAKE_TIME = datetime(2026, 12, 1, 14, 32, 10, tzinfo=UTC)
WINDOW = timedelta(hours=3)


@pytest.fixture
def inbox(tmp_path: Path) -> Path:
    folder = tmp_path / "inbox"
    folder.mkdir()
    return folder


@pytest.fixture
def importer(session_factory: sessionmaker[Session], inbox: Path) -> RecordingImporter:
    return RecordingImporter(session_factory, inbox, WINDOW)


def add_project(
    session_factory: sessionmaker[Session],
    name: str,
    saves: list[datetime],
    *,
    missing: bool = False,
    genre: str | None = None,
) -> tuple[int, list[int]]:
    with session_factory() as session, session.begin():
        project = Project(path=f"/music/{name}.als", name=name, folder="/music", missing=missing)
        session.add(project)
        session.flush()
        versions = []
        for saved_at in saves:
            version = ProjectVersion(
                project_id=project.id,
                content_hash=hashlib.sha256(f"{name}{saved_at}".encode()).hexdigest(),
                saved_at=saved_at,
                source=VersionSource.SAVE,
                file_size_bytes=1,
                snapshot_schema_version=1,
                snapshot={},
            )
            session.add(version)
            session.flush()
            versions.append(version.id)
        if genre is not None:
            tag = Tag(name=genre, category=TagCategory.GENRE)
            session.add(tag)
            session.flush()
            session.add(ProjectTag(project_id=project.id, tag_id=tag.id))
        return project.id, versions


def recording(session_factory: sessionmaker[Session], recording_id: int) -> Recording:
    with session_factory() as session:
        found = session.get(Recording, recording_id)
        assert found is not None
        return found


# --- Ingest and matching ---------------------------------------------------------------


def test_take_is_matched_to_the_version_saved_before_it(
    importer: RecordingImporter, session_factory: sessionmaker[Session], inbox: Path
) -> None:
    project_id, versions = add_project(
        session_factory,
        "Track A",
        [
            TAKE_TIME - timedelta(hours=2),
            TAKE_TIME - timedelta(minutes=5),
            TAKE_TIME + timedelta(minutes=10),
        ],
    )
    add_project(session_factory, "Older", [TAKE_TIME - timedelta(hours=1)])

    result = importer.ingest(write_take(inbox, noise(2, -20)))

    assert result.status is IngestStatus.CREATED
    assert result.recording_id is not None
    stored = recording(session_factory, result.recording_id)
    assert stored.project_id == project_id
    assert stored.version_id == versions[1]
    assert stored.assignment is RecordingAssignment.AUTO
    assert stored.analysis_status is AnalysisStatus.DONE
    assert stored.started_at == TAKE_TIME
    assert stored.duration_s == 2
    m = AudioMeasurements.model_validate(stored.measurements)
    assert m.integrated_lufs is not None


def test_take_without_a_recent_save_is_unassigned(
    importer: RecordingImporter, session_factory: sessionmaker[Session], inbox: Path
) -> None:
    add_project(session_factory, "Old", [TAKE_TIME - timedelta(hours=4)])
    add_project(session_factory, "Gone", [TAKE_TIME - timedelta(minutes=1)], missing=True)

    result = importer.ingest(write_take(inbox, noise(1, -20)))

    assert result.recording_id is not None
    stored = recording(session_factory, result.recording_id)
    assert stored.project_id is None
    assert stored.version_id is None
    assert stored.assignment is RecordingAssignment.UNASSIGNED


def test_a_take_is_registered_once(importer: RecordingImporter, inbox: Path) -> None:
    path = write_take(inbox, noise(1, -20))
    first = importer.ingest(path)
    again = importer.ingest(path)
    assert again.status is IngestStatus.UNCHANGED
    assert again.recording_id == first.recording_id


def test_files_that_are_not_takes_in_the_inbox_are_rejected(
    importer: RecordingImporter, inbox: Path, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    outside = write_take(elsewhere, noise(1, -20))
    assert importer.ingest(outside).status is IngestStatus.REJECTED
    renamed = inbox / "notes.json"
    renamed.write_text("{}")
    assert importer.ingest(renamed).status is IngestStatus.REJECTED
    assert not is_take_sidecar(inbox / "take-2026-12-01T143210Z.json.partial")


def test_a_broken_take_is_not_registered(
    importer: RecordingImporter, session_factory: sessionmaker[Session], inbox: Path
) -> None:
    path = write_take(inbox, noise(1, -20))
    path.with_suffix(".wav").write_bytes(b"RIFF")
    result = importer.ingest(path)
    assert result.status is IngestStatus.INVALID
    assert "ends inside the header" in result.message
    with session_factory() as session:
        assert session.scalars(select(Recording)).all() == []


def test_a_failed_analysis_is_stored_with_its_error(
    session_factory: sessionmaker[Session], inbox: Path
) -> None:
    def broken(_path: Path) -> AudioMeasurements:
        msg = "decoder exploded"
        raise RuntimeError(msg)

    importer = RecordingImporter(session_factory, inbox, WINDOW, measure=broken)
    result = importer.ingest(write_take(inbox, noise(1, -20)))
    assert result.recording_id is not None
    stored = recording(session_factory, result.recording_id)
    assert stored.analysis_status is AnalysisStatus.FAILED
    assert stored.analysis_error == "RuntimeError: decoder exploded"
    assert stored.measurements is None


def test_scan_registers_every_take(importer: RecordingImporter, inbox: Path) -> None:
    write_take(inbox, noise(1, -20))
    write_take(inbox, noise(1, -20), started_at=TAKE_TIME + timedelta(minutes=1))
    (inbox / "readme.txt").write_text("not a take")
    results = importer.scan()
    assert [r.status for r in results] == [IngestStatus.CREATED, IngestStatus.CREATED]


def test_scan_without_an_inbox(session_factory: sessionmaker[Session], tmp_path: Path) -> None:
    importer = RecordingImporter(session_factory, tmp_path / "nowhere", WINDOW)
    assert importer.scan() == []


def test_manual_assignment_uses_the_save_before_the_take(
    importer: RecordingImporter, session_factory: sessionmaker[Session], inbox: Path
) -> None:
    later_id, later_versions = add_project(
        session_factory, "Later", [TAKE_TIME + timedelta(hours=1)]
    )
    other_id, other_versions = add_project(
        session_factory, "Other", [TAKE_TIME - timedelta(days=3), TAKE_TIME + timedelta(days=1)]
    )
    result = importer.ingest(write_take(inbox, noise(1, -20)))
    assert result.recording_id is not None
    with session_factory() as session, session.begin():
        stored = session.get(Recording, result.recording_id)
        assert stored is not None
        assign(session, stored, session.get(Project, other_id))
        assert (stored.project_id, stored.version_id) == (other_id, other_versions[0])
        assert stored.assignment is RecordingAssignment.MANUAL
        assign(session, stored, session.get(Project, later_id))
        assert (stored.project_id, stored.version_id) == (later_id, None)
        assert later_versions


# --- Inbox watcher -----------------------------------------------------------------------


def test_watcher_registers_a_take_once_its_json_appears(
    importer: RecordingImporter, session_factory: sessionmaker[Session], inbox: Path
) -> None:
    write_take(inbox, noise(1, -20), started_at=TAKE_TIME - timedelta(hours=1))
    processed: list[Path | None] = []
    done = threading.Event()

    def on_processed(path: Path | None) -> None:
        processed.append(path)
        if path is not None and path.name == "take-2026-12-01T143210Z.json":
            done.set()

    watcher = InboxWatcher(importer, debounce_seconds=0.05, on_processed=on_processed)
    watcher.start()
    try:
        wait_for(lambda: None in processed)  # the initial scan registered the existing take
        # audio_monitor writes the JSON as .partial and renames it when the take is complete.
        staging = inbox / "staging"
        staging.mkdir()
        sidecar = write_take(staging, noise(1, -20))
        sidecar.with_suffix(".wav").rename(inbox / sidecar.with_suffix(".wav").name)
        partial = inbox / f"{sidecar.name}.partial"
        sidecar.rename(partial)
        partial.rename(inbox / sidecar.name)
        assert done.wait(10)
    finally:
        watcher.stop()
    with session_factory() as session:
        assert len(session.scalars(select(Recording)).all()) == 2


def test_watcher_survives_a_failing_job(
    session_factory: sessionmaker[Session], inbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    importer = RecordingImporter(session_factory, inbox, WINDOW)

    def explode() -> list[object]:
        msg = "boom"
        raise RuntimeError(msg)

    monkeypatch.setattr(importer, "scan", explode)
    processed: list[Path | None] = []
    watcher = InboxWatcher(importer, debounce_seconds=0.05, on_processed=processed.append)
    watcher.start()
    try:
        wait_for(lambda: None in processed)
        path = write_take(inbox, noise(1, -20))
        wait_for(lambda: path in processed)
    finally:
        watcher.stop()


# --- Settings ----------------------------------------------------------------------------


def test_inbox_must_be_absolute() -> None:
    with pytest.raises(ValidationError, match="inbox must be an absolute path"):
        Settings(inbox=Path("relative/inbox"))
    with pytest.raises(ValidationError):
        Settings(recording_match_hours=0)


def test_app_watches_the_inbox(tmp_path: Path, inbox: Path) -> None:
    write_take(inbox, noise(1, -20))
    settings = Settings(data_dir=tmp_path / "data", roots=[], inbox=inbox, watch=True)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8765") as client:
        wait_for(lambda: len(client.get("/api/recordings").json()) == 1)


# --- API ---------------------------------------------------------------------------------


@pytest.fixture
def api_inbox(client: TestClient) -> tuple[TestClient, RecordingImporter, sessionmaker[Session]]:
    importer: RecordingImporter = client.app.state.recording_importer  # type: ignore[attr-defined]
    importer.inbox.mkdir(exist_ok=True)
    factory: sessionmaker[Session] = client.app.state.session_factory  # type: ignore[attr-defined]
    return client, importer, factory


def test_api_lists_and_details_recordings(
    api_inbox: tuple[TestClient, RecordingImporter, sessionmaker[Session]],
) -> None:
    client, importer, factory = api_inbox
    project_id, versions = add_project(factory, "Track A", [TAKE_TIME - timedelta(minutes=5)])
    audio = noise(3, -20)
    audio[seconds(1)] = [1.0, 1.0]
    first = importer.ingest(write_take(importer.inbox, audio))
    importer.ingest(
        write_take(importer.inbox, noise(1, -20), started_at=TAKE_TIME - timedelta(days=1))
    )

    rows = client.get("/api/recordings").json()
    assert [r["assignment"] for r in rows] == ["auto", "unassigned"]
    row = rows[0]
    assert row["project_name"] == "Track A"
    assert row["version_saved_at"] == "2026-12-01T14:27:10Z"
    assert row["issue_counts"]["warning"] == 1
    assert row["clipped_samples"] == 2
    assert row["file_name"] == "take-2026-12-01T143210Z.wav"

    assert len(client.get("/api/recordings", params={"project_id": project_id}).json()) == 1
    unassigned = client.get("/api/recordings", params={"assignment": "unassigned"}).json()
    assert len(unassigned) == 1

    detail = client.get(f"/api/recordings/{first.recording_id}").json()
    assert detail["version_id"] == versions[0]
    assert [i["rule"] for i in detail["issues"]] == ["clipping"]
    assert detail["issues"][0]["time_ranges"] == [{"start_s": 1.0, "end_s": 1.0}]
    assert detail["genres"] == []
    assert detail["reference"] is None
    assert len(detail["rules"]) == 7
    assert detail["measurements"]["sample_rate"] == 48_000
    assert client.get("/api/recordings/999").status_code == 404


def test_api_reassigns_and_unassigns(
    api_inbox: tuple[TestClient, RecordingImporter, sessionmaker[Session]],
) -> None:
    client, importer, factory = api_inbox
    project_id, versions = add_project(factory, "Track B", [TAKE_TIME - timedelta(days=2)])
    result = importer.ingest(write_take(importer.inbox, noise(1, -20)))
    url = f"/api/recordings/{result.recording_id}"

    detail = client.patch(url, json={"project_id": project_id}).json()
    assert (detail["project_id"], detail["version_id"], detail["assignment"]) == (
        project_id,
        versions[0],
        "manual",
    )
    detail = client.patch(url, json={"project_id": None}).json()
    assert (detail["project_id"], detail["assignment"]) == (None, "unassigned")
    assert client.patch(url, json={"project_id": 999}).status_code == 404
    assert client.patch(url, json={"project": 1}).status_code == 422


def test_api_references_drive_band_issues(
    api_inbox: tuple[TestClient, RecordingImporter, sessionmaker[Session]],
) -> None:
    client, importer, factory = api_inbox
    project_id, _ = add_project(
        factory, "Track C", [TAKE_TIME - timedelta(minutes=1)], genre="Techno"
    )
    base = noise(10, -20)
    reference_take = importer.ingest(
        write_take(importer.inbox, base, started_at=TAKE_TIME - timedelta(days=5))
    )
    mix = importer.ingest(write_take(importer.inbox, band_boost(base, 200, 500, 6.0)))
    mix_url = f"/api/recordings/{mix.recording_id}"

    before = client.get(mix_url).json()
    assert before["genres"] == ["techno"]
    assert before["reference"] is None
    assert "low_mid_buildup" not in [i["rule"] for i in before["issues"]]

    made = client.post(
        f"/api/recordings/{reference_take.recording_id}/reference",
        json={"name": "  Some reference ", "genre": "TECHNO"},
    )
    assert made.status_code == 201
    reference = made.json()
    assert (reference["name"], reference["genre"]) == ("Some reference", "techno")
    assert reference["bands_db"]["low_mid"] < 0

    after = client.get(mix_url).json()
    assert after["reference"]["count"] == 1
    assert "low_mid_buildup" in [i["rule"] for i in after["issues"]]
    assert (
        client.get("/api/recordings", params={"project_id": project_id}).json()[0]["issue_counts"][
            "warning"
        ]
        >= 1
    )

    taken = client.get(f"/api/recordings/{reference_take.recording_id}").json()
    assert taken["assignment"] == "reference"
    again = client.post(
        f"/api/recordings/{reference_take.recording_id}/reference",
        json={"name": "x", "genre": "techno"},
    )
    assert again.status_code == 409
    moved = client.patch(
        f"/api/recordings/{reference_take.recording_id}", json={"project_id": project_id}
    )
    assert moved.status_code == 409

    assert [r["name"] for r in client.get("/api/references").json()] == ["Some reference"]
    assert client.delete(f"/api/references/{reference['id']}").status_code == 204
    assert client.delete(f"/api/references/{reference['id']}").status_code == 404
    restored = client.get(f"/api/recordings/{reference_take.recording_id}").json()
    assert restored["assignment"] == "unassigned"
    assert client.get(mix_url).json()["reference"] is None


def test_api_reference_needs_measurements(
    api_inbox: tuple[TestClient, RecordingImporter, sessionmaker[Session]],
) -> None:
    client, importer, _ = api_inbox
    silent = importer.ingest(write_take(importer.inbox, np.zeros((48_000, 2))))
    response = client.post(
        f"/api/recordings/{silent.recording_id}/reference", json={"name": "x", "genre": "y"}
    )
    assert response.status_code == 409
