import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.changes.service import get_changes
from project_desk.db.models import ProjectVersion
from project_desk.importer import Importer
from tests import als_builder as b


def write_set(path: Path, track_names: list[str], *, tempo: float, mtime: float) -> None:
    tracks = "".join(
        b.track(track_id=str(i), name=name, devices=b.native("Eq8"))
        for i, name in enumerate(track_names)
    )
    path.write_bytes(b.compress(b.live_set(tracks, main=b.main_track(tempo=tempo))))
    os.utime(path, (mtime, mtime))


@pytest.fixture
def versions(session_factory: sessionmaker[Session], music_root: Path) -> list[int]:
    """Two saves of one set: the second adds three tracks and changes the tempo."""
    importer = Importer(session_factory, [music_root])
    path = music_root / "song.als"
    write_set(path, ["Kick"], tempo=120, mtime=1_700_000_000)
    importer.import_set(path)
    write_set(path, ["Kick", "Bass", "Pad", "Lead"], tempo=124, mtime=1_700_000_100)
    importer.import_set(path)

    with session_factory() as session:
        return list(session.scalars(select(ProjectVersion.id).order_by(ProjectVersion.saved_at)))


def test_first_version_has_no_changes(
    session_factory: sessionmaker[Session], versions: list[int]
) -> None:
    view = get_changes(session_factory, versions[0])

    assert view is not None
    assert (view.previous_version_id, view.changes, view.template) == (None, [], [])


def test_changes_and_grouped_sentences_are_computed_on_request(
    session_factory: sessionmaker[Session], versions: list[int]
) -> None:
    view = get_changes(session_factory, versions[1])

    assert view is not None
    assert view.previous_version_id == versions[0]
    assert view.template == [
        "Tempo changed from 120 to 124 BPM.",
        "Added 3 midi tracks: 'Bass', 'Pad' and 'Lead'.",
    ]
    assert get_changes(session_factory, 999) is None


def test_api_changes(client: TestClient, music_root: Path) -> None:
    path = music_root / "song.als"
    write_set(path, ["Kick"], tempo=120, mtime=1_700_000_000)
    client.post("/api/scan")
    write_set(path, ["Kick", "Bass", "Pad", "Lead"], tempo=124, mtime=1_700_000_100)
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]
    newest, oldest = client.get(f"/api/projects/{project_id}/versions").json()

    changes = client.get(f"/api/versions/{newest['id']}/changes").json()

    assert changes["previous_version_id"] == oldest["id"]
    assert [c["kind"] for c in changes["changes"]] == ["tempo_changed"] + ["track_added"] * 3
    assert changes["template"][1] == "Added 3 midi tracks: 'Bass', 'Pad' and 'Lead'."
    assert "summary" not in changes
    assert client.get("/api/versions/999/changes").status_code == 404
    assert client.get("/api/llm/usage").status_code == 404
