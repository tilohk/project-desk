import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests import als_builder as b


def write_set(root: Path, name: str, *, tempo: float = 120, mtime: float = 1_700_000_000) -> Path:
    path = root / f"{name}.als"
    devices = b.native("Eq8") + b.plugin("Pigments")
    xml = b.live_set(
        b.track(name="Lead", devices=devices, arrangement=b.clip("A", 0, 16))
        + b.track("AudioTrack", track_id="2", name="Vox"),
        main=b.main_track(tempo=tempo),
    )
    path.write_bytes(b.compress(xml))
    os.utime(path, (mtime, mtime))
    return path


@pytest.fixture
def songs(client: TestClient, music_root: Path) -> dict[str, int]:
    write_set(music_root, "dub techno", tempo=124, mtime=1_700_000_000)
    write_set(music_root, "ambient", tempo=90, mtime=1_700_100_000)
    assert client.post("/api/scan").json()["created"] == 2
    return {p["name"]: p["id"] for p in client.get("/api/projects").json()}


def tag(client: TestClient, name: str, category: str = "genre") -> dict[str, Any]:
    response = client.post("/api/tags", json={"name": name, "category": category})
    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    return body


# Projects


@pytest.mark.usefixtures("songs")
def test_projects_are_listed_newest_first(client: TestClient) -> None:
    projects = client.get("/api/projects").json()

    assert [p["name"] for p in projects] == ["ambient", "dub techno"]
    first = projects[0]
    assert first["tempo_bpm"] == 90
    assert first["time_signature"] == "4/4"
    assert first["track_count"] == 2
    assert first["version_count"] == 1
    assert first["status"] == "in_progress"
    assert first["tags"] == []


def test_projects_can_be_searched_and_filtered(client: TestClient, songs: dict[str, int]) -> None:
    dub = tag(client, "dub")
    client.put(f"/api/projects/{songs['dub techno']}/tags", json={"tag_ids": [dub["id"]]})
    client.patch(f"/api/projects/{songs['ambient']}", json={"status": "done"})

    def names(**params: Any) -> list[str]:
        return [p["name"] for p in client.get("/api/projects", params=params).json()]

    assert names(q="TECHNO") == ["dub techno"]
    assert names(q="%") == []  # wildcards are literal
    assert names(status="done") == ["ambient"]
    assert names(tag_id=dub["id"]) == ["dub techno"]


@pytest.mark.usefixtures("songs")
def test_missing_projects_are_hidden_by_default(client: TestClient, music_root: Path) -> None:
    (music_root / "ambient.als").unlink()
    assert client.post("/api/scan").json()["marked_missing"] == 1

    assert [p["name"] for p in client.get("/api/projects").json()] == ["dub techno"]
    everything = client.get("/api/projects", params={"include_missing": True}).json()
    assert {p["name"]: p["missing"] for p in everything} == {"ambient": True, "dub techno": False}


def test_project_detail_includes_latest_snapshot(client: TestClient, songs: dict[str, int]) -> None:
    detail = client.get(f"/api/projects/{songs['dub techno']}").json()

    assert detail["path"].endswith("dub techno.als")
    snapshot = detail["latest_version"]["snapshot"]
    assert [t["name"] for t in snapshot["tracks"]] == ["Lead", "Vox"]
    assert [d["name"] for d in snapshot["tracks"][0]["devices"]] == ["Eq8", "Pigments"]
    assert detail["notes"] == []
    assert detail["releases"] == []


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("GET", "/api/projects/999", None),
        ("PATCH", "/api/projects/999", {"status": "done"}),
        ("PUT", "/api/projects/999/tags", {"tag_ids": []}),
        ("GET", "/api/projects/999/versions", None),
        ("GET", "/api/versions/999", None),
        ("GET", "/api/projects/999/notes", None),
        ("POST", "/api/projects/999/notes", {"text": "x"}),
        ("PATCH", "/api/notes/999", {"done": True}),
        ("DELETE", "/api/notes/999", None),
        ("DELETE", "/api/tags/999", None),
        ("GET", "/api/releases/999", None),
        ("PATCH", "/api/releases/999", {"title": "x"}),
        ("PUT", "/api/releases/999/tracks", {"project_ids": []}),
        ("DELETE", "/api/releases/999", None),
    ],
)
def test_unknown_ids_return_404(
    client: TestClient, method: str, url: str, body: dict[str, Any] | None
) -> None:
    assert client.request(method, url, json=body).status_code == 404


def test_project_status_must_be_known(client: TestClient, songs: dict[str, int]) -> None:
    response = client.patch(f"/api/projects/{songs['ambient']}", json={"status": "famous"})

    assert response.status_code == 422


# Versions


def test_versions_are_listed_newest_first(
    client: TestClient, songs: dict[str, int], music_root: Path
) -> None:
    write_set(music_root, "ambient", tempo=95, mtime=1_700_200_000)
    client.post("/api/scan")

    versions = client.get(f"/api/projects/{songs['ambient']}/versions").json()

    assert [(v["tempo_bpm"], v["track_count"], v["source"]) for v in versions] == [
        (95, 2, "save"),
        (90, 2, "save"),
    ]
    detail = client.get(f"/api/versions/{versions[1]['id']}").json()
    assert detail["snapshot"]["tempo_bpm"] == 90
    assert detail["project_id"] == songs["ambient"]


# Notes


def test_notes_lifecycle(client: TestClient, songs: dict[str, int]) -> None:
    project_id = songs["ambient"]
    latest = client.get(f"/api/projects/{project_id}").json()["latest_version"]["id"]

    created = client.post(
        f"/api/projects/{project_id}/notes", json={"text": "  fix the low end  "}
    ).json()
    assert created["text"] == "fix the low end"
    assert created["version_id"] == latest
    assert client.get("/api/projects").json()[0]["open_note_count"] == 1

    updated = client.patch(f"/api/notes/{created['id']}", json={"done": True}).json()
    assert updated["done"] is True
    assert client.get("/api/projects").json()[0]["open_note_count"] == 0

    renamed = client.patch(f"/api/notes/{created['id']}", json={"text": "low end fixed"}).json()
    assert renamed["text"] == "low end fixed"
    assert [n["text"] for n in client.get(f"/api/projects/{project_id}/notes").json()] == [
        "low end fixed"
    ]

    assert client.delete(f"/api/notes/{created['id']}").status_code == 204
    assert client.get(f"/api/projects/{project_id}/notes").json() == []


def test_note_can_reference_a_version_of_its_own_project_only(
    client: TestClient, songs: dict[str, int]
) -> None:
    other_version = client.get(f"/api/projects/{songs['dub techno']}/versions").json()[0]["id"]
    own_version = client.get(f"/api/projects/{songs['ambient']}/versions").json()[0]["id"]
    url = f"/api/projects/{songs['ambient']}/notes"

    assert client.post(url, json={"text": "x", "version_id": other_version}).status_code == 404
    assert client.post(url, json={"text": "x", "version_id": own_version}).status_code == 201


@pytest.mark.parametrize("body", [{"text": ""}, {"text": "   "}, {"text": "x" * 10_001}, {}])
def test_invalid_notes_are_rejected(
    client: TestClient, songs: dict[str, int], body: dict[str, str]
) -> None:
    response = client.post(f"/api/projects/{songs['ambient']}/notes", json=body)

    assert response.status_code == 422


def test_unknown_fields_are_rejected(client: TestClient, songs: dict[str, int]) -> None:
    response = client.post(
        f"/api/projects/{songs['ambient']}/notes", json={"text": "x", "project_id": 1}
    )

    assert response.status_code == 422


# Tags


def test_tags_are_normalized_and_unique_per_category(client: TestClient) -> None:
    created = tag(client, "  Dub Techno ")

    assert created["name"] == "dub techno"
    assert (
        client.post("/api/tags", json={"name": "DUB TECHNO", "category": "genre"}).status_code
        == 409
    )
    assert tag(client, "dub techno", "mood")["category"] == "mood"
    assert [t["category"] for t in client.get("/api/tags").json()] == ["genre", "mood"]


def test_project_tags_can_be_set_and_replaced(client: TestClient, songs: dict[str, int]) -> None:
    dub = tag(client, "dub")
    dark = tag(client, "dark", "mood")
    url = f"/api/projects/{songs['ambient']}/tags"

    both = client.put(url, json={"tag_ids": [dark["id"], dub["id"]]}).json()
    assert [(t["name"], t["source"]) for t in both["tags"]] == [
        ("dub", "manual"),
        ("dark", "manual"),
    ]

    only_dark = client.put(url, json={"tag_ids": [dark["id"]]}).json()
    assert [t["name"] for t in only_dark["tags"]] == ["dark"]

    assert client.put(url, json={"tag_ids": [dark["id"], 999]}).status_code == 404


def test_deleting_a_tag_removes_it_from_projects(client: TestClient, songs: dict[str, int]) -> None:
    dub = tag(client, "dub")
    client.put(f"/api/projects/{songs['ambient']}/tags", json={"tag_ids": [dub["id"]]})

    assert client.delete(f"/api/tags/{dub['id']}").status_code == 204
    assert client.get(f"/api/projects/{songs['ambient']}").json()["tags"] == []


# Releases


def test_release_lifecycle(client: TestClient, songs: dict[str, int]) -> None:
    created = client.post(
        "/api/releases", json={"title": "Night Moves", "kind": "ep", "planned_date": "2027-03-01"}
    )
    assert created.status_code == 201
    release_id = created.json()["id"]

    ordered = client.put(
        f"/api/releases/{release_id}/tracks",
        json={"project_ids": [songs["dub techno"], songs["ambient"]]},
    ).json()
    assert [(t["position"], t["project"]["name"]) for t in ordered["tracks"]] == [
        (1, "dub techno"),
        (2, "ambient"),
    ]

    reordered = client.put(
        f"/api/releases/{release_id}/tracks", json={"project_ids": [songs["ambient"]]}
    ).json()
    assert [t["project"]["name"] for t in reordered["tracks"]] == ["ambient"]

    detail = client.get(f"/api/projects/{songs['ambient']}").json()
    assert detail["releases"] == [{"id": release_id, "title": "Night Moves", "kind": "ep"}]

    renamed = client.patch(
        f"/api/releases/{release_id}", json={"title": "Night Moves II", "planned_date": None}
    ).json()
    assert (renamed["title"], renamed["kind"], renamed["planned_date"]) == (
        "Night Moves II",
        "ep",
        None,
    )
    assert client.patch(f"/api/releases/{release_id}", json={"kind": None}).json()["kind"] == "ep"

    assert [r["title"] for r in client.get("/api/releases").json()] == ["Night Moves II"]
    assert client.get(f"/api/releases/{release_id}").json()["tracks"][0]["position"] == 1
    assert client.delete(f"/api/releases/{release_id}").status_code == 204
    assert client.get("/api/releases").json() == []


def test_release_tracks_must_exist_and_be_unique(client: TestClient, songs: dict[str, int]) -> None:
    release_id = client.post("/api/releases", json={"title": "EP", "kind": "ep"}).json()["id"]
    url = f"/api/releases/{release_id}/tracks"

    assert client.put(url, json={"project_ids": [999]}).status_code == 404
    duplicate = [songs["ambient"], songs["ambient"]]
    assert client.put(url, json={"project_ids": duplicate}).status_code == 422


def test_release_title_and_kind_are_validated(client: TestClient) -> None:
    assert client.post("/api/releases", json={"title": " ", "kind": "ep"}).status_code == 422
    assert client.post("/api/releases", json={"title": "x", "kind": "mixtape"}).status_code == 422
