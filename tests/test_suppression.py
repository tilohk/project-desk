"""Artistic choices: suppression rules, "worse than accepted", and the API (ADR 0012)."""

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from project_desk.checks import Issue, Severity
from project_desk.checks.suppression import (
    Acceptance,
    apply_suppressions,
    default_tolerance,
    is_worse,
    shared_target,
)
from project_desk.recordings import RecordingImporter
from tests import als_builder as b
from tests.synthetic_audio import noise, seconds, write_take
from tests.test_recordings import TAKE_TIME, add_project


def issue(
    rule: str = "true_peak",
    value: float | None = 0.5,
    threshold: float | None = -1.0,
    target_id: str | None = "main",
) -> Issue:
    return Issue(
        rule=rule,
        severity=Severity.WARNING,
        message="m",
        target_id=target_id,
        value=value,
        threshold=threshold,
        unit="dB",
    )


def accept(
    rule: str = "true_peak",
    value: float | None = 0.5,
    *,
    project_id: int | None = 1,
    target_id: str | None = "main",
    tolerance: float | None = None,
    id: int = 1,
) -> Acceptance:
    return Acceptance(
        id=id,
        project_id=project_id,
        rule=rule,
        target_id=target_id,
        accepted_value=value,
        tolerance=tolerance,
    )


# --- Matching ------------------------------------------------------------------------------


def test_an_accepted_issue_is_removed_and_listed() -> None:
    kept = issue("clipping", 10, 0)
    result = apply_suppressions([issue(), kept], [accept()], project_id=1)

    assert result.remaining == [kept]
    assert [(a.issue.rule, a.acceptance.id) for a in result.accepted] == [("true_peak", 1)]
    assert result.worse == {}


@pytest.mark.parametrize(
    ("rule", "project_id", "matches"),
    [
        (accept(project_id=1), 1, True),
        (accept(project_id=1), 2, False),  # another project's choice
        (accept(project_id=None), 2, True),  # all projects
        (accept(project_id=None), None, True),  # a take without a project
        (accept(project_id=1), None, False),
        (accept(target_id="sub"), 1, False),  # another target
        (accept(target_id=None), 1, True),  # any target
        (accept(rule="phase"), 1, False),
    ],
)
def test_what_a_rule_matches(rule: Acceptance, project_id: int | None, matches: bool) -> None:
    result = apply_suppressions([issue()], [rule], project_id)
    assert bool(result.accepted) is matches


def test_the_most_specific_rule_decides() -> None:
    loose = accept(project_id=None, target_id=None, value=5.0, id=1)
    strict = accept(project_id=1, value=0.0, id=2)
    result = apply_suppressions([issue(value=1.5)], [loose, strict], project_id=1)

    # The project's own rule (accepted at 0.0) wins, and 1.5 is worse than that.
    assert result.worse[issue(value=1.5).fingerprint].id == 2


# --- Worse than accepted ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("found", "worse"),
    [(0.5, False), (0.0, False), (1.5, False), (1.6, True)],
)
def test_worse_above_a_maximum(found: float, worse: bool) -> None:
    # True peak accepted at +0.5 dBTP, default tolerance 1 dB.
    assert is_worse(issue(value=found), accept(value=0.5)) is worse


def test_worse_below_a_minimum() -> None:
    # Low end correlation: lower is worse. Accepted 0.2, tolerance 0.2.
    def low_end(value: float) -> Issue:
        return issue("low_end_stereo", value, 0.5, "low_end")

    rule = accept("low_end_stereo", 0.2, target_id="low_end")
    assert not is_worse(low_end(0.1), rule)
    assert is_worse(low_end(-0.1), rule)
    assert not is_worse(low_end(0.45), rule)


def test_clipped_samples_are_worse_when_more_than_doubled() -> None:
    rule = accept("clipping", 100)
    assert not is_worse(issue("clipping", 200, 0), rule)
    assert is_worse(issue("clipping", 201, 0), rule)


def test_tolerance_can_be_changed() -> None:
    assert is_worse(issue(value=0.8), accept(value=0.5, tolerance=0.2))
    assert not is_worse(issue(value=0.8), accept(value=0.5, tolerance=0.5))
    # A relative tolerance stays relative.
    assert not is_worse(issue("clipping", 290, 0), accept("clipping", 100, tolerance=2.0))


def test_issues_without_numbers_are_never_worse() -> None:
    assert not is_worse(issue("missing_sample", None, None), accept("missing_sample", None))
    assert not is_worse(issue(value=9.0), accept(value=None))


def test_defaults_and_shared_targets() -> None:
    assert default_tolerance("clipping").relative
    assert default_tolerance("unknown").amount == 1.0
    assert shared_target("low_mid") == "low_mid"
    assert shared_target("main") == "main"
    assert shared_target("track-17") is None
    assert shared_target(None) is None


# --- API --------------------------------------------------------------------------------------


@pytest.fixture
def api(client: TestClient) -> tuple[TestClient, RecordingImporter, sessionmaker[Session]]:
    importer: RecordingImporter = client.app.state.recording_importer  # type: ignore[attr-defined]
    importer.inbox.mkdir(exist_ok=True)
    factory: sessionmaker[Session] = client.app.state.session_factory  # type: ignore[attr-defined]
    return client, importer, factory


def clipped_take(importer: RecordingImporter, samples: int, minutes: int = 0) -> int:
    audio = noise(3, -20)
    audio[seconds(1) : seconds(1) + samples] = 1.0
    path = write_take(importer.inbox, audio, started_at=TAKE_TIME + timedelta(minutes=minutes))
    result = importer.ingest(path)
    assert result.recording_id is not None
    return result.recording_id


def test_api_accepting_an_issue_on_a_take(
    api: tuple[TestClient, RecordingImporter, sessionmaker[Session]],
) -> None:
    client, importer, factory = api
    project_id, _ = add_project(factory, "Track A", [TAKE_TIME - timedelta(minutes=5)])
    first = clipped_take(importer, 50)
    fingerprint = client.get(f"/api/recordings/{first}").json()["issues"][0]["fingerprint"]

    created = client.post(
        "/api/suppressions",
        json={"recording_id": first, "fingerprint": fingerprint, "reason": " drop clips "},
    )

    assert created.status_code == 201
    rule = created.json()
    assert (rule["scope"], rule["project_id"], rule["project_name"]) == (
        "project",
        project_id,
        "Track A",
    )
    assert (rule["rule"], rule["target_id"], rule["accepted_value"]) == ("clipping", "main", 100)
    assert (rule["tolerance"], rule["tolerance_relative"], rule["tolerance_is_default"]) == (
        1.0,
        True,
        True,
    )
    assert rule["reason"] == "drop clips"

    detail = client.get(f"/api/recordings/{first}").json()
    assert detail["issues"] == []
    assert [a["issue"]["rule"] for a in detail["accepted"]] == ["clipping"]
    assert client.get("/api/recordings").json()[0]["issue_counts"]["warning"] == 0

    # A later take with many more clipped samples brings the issue back.
    later = clipped_take(importer, 400, minutes=10)
    detail = client.get(f"/api/recordings/{later}").json()
    assert [i["rule"] for i in detail["issues"]] == ["clipping"]
    assert detail["worse"][0]["fingerprint"] == fingerprint
    assert detail["worse"][0]["suppression"]["accepted_value"] == 100
    assert detail["accepted"] == []

    # Undo: the first take reports the issue again.
    assert client.delete(f"/api/suppressions/{rule['id']}").status_code == 204
    assert len(client.get(f"/api/recordings/{first}").json()["issues"]) == 1
    assert client.delete(f"/api/suppressions/{rule['id']}").status_code == 404


def test_api_rule_for_all_projects_and_unassigned_takes(
    api: tuple[TestClient, RecordingImporter, sessionmaker[Session]],
) -> None:
    client, importer, _ = api
    take = clipped_take(importer, 10)  # no project saved: unassigned
    fingerprint = "clipping:main"

    refused = client.post(
        "/api/suppressions", json={"recording_id": take, "fingerprint": fingerprint}
    )
    assert refused.status_code == 409

    created = client.post(
        "/api/suppressions",
        json={"recording_id": take, "fingerprint": fingerprint, "scope": "all"},
    ).json()
    assert (created["scope"], created["project_id"], created["target_id"]) == ("all", None, "main")
    assert client.get(f"/api/recordings/{take}").json()["issues"] == []
    assert len(client.get("/api/suppressions").json()) == 1


def test_api_set_check_for_all_projects_matches_any_track(
    client: TestClient, music_root: Path
) -> None:
    tracks = b.track(name="Kick", volume=2.0, arrangement=b.clip("A", 0, 16))
    (music_root / "a.als").write_bytes(b.compress(b.live_set(tracks)))
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]

    created = client.post(
        "/api/suppressions",
        json={"project_id": project_id, "fingerprint": "track_gain_high:1", "scope": "all"},
    ).json()

    # Track ids only mean something inside one project.
    assert (created["target_id"], created["target"]) == (None, None)
    body = client.get(f"/api/projects/{project_id}/issues").json()
    assert body["issues"] == []
    assert body["accepted"][0]["suppression"]["id"] == created["id"]
    assert len(client.get("/api/suppressions", params={"project_id": project_id}).json()) == 1
    assert client.get("/api/suppressions", params={"project_id": 999}).json()[0]["scope"] == "all"


def test_api_changing_reason_and_tolerance(client: TestClient, music_root: Path) -> None:
    tracks = b.track(name="Kick", volume=2.0, arrangement=b.clip("A", 0, 16))
    (music_root / "a.als").write_bytes(b.compress(b.live_set(tracks)))
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]
    rule = client.post(
        "/api/suppressions",
        json={"project_id": project_id, "fingerprint": "track_gain_high:1", "reason": "x"},
    ).json()
    assert (rule["target"], rule["accepted_value"], rule["unit"]) == ("'Kick'", 6.02, "dB")

    changed = client.patch(f"/api/suppressions/{rule['id']}", json={"tolerance": 3}).json()
    assert (changed["tolerance"], changed["tolerance_is_default"], changed["reason"]) == (
        3.0,
        False,
        "x",
    )
    changed = client.patch(
        f"/api/suppressions/{rule['id']}", json={"tolerance": None, "reason": ""}
    ).json()
    assert (changed["tolerance"], changed["tolerance_is_default"], changed["reason"]) == (
        1.0,
        True,
        None,
    )
    assert client.patch("/api/suppressions/999", json={}).status_code == 404


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"fingerprint": "x"}, 422),  # no source
        ({"fingerprint": "x", "project_id": 1, "recording_id": 1}, 422),  # two sources
        ({"fingerprint": "x", "project_id": 999}, 404),
        ({"fingerprint": "x", "recording_id": 999}, 404),
        ({"fingerprint": "x", "project_id": 1, "tolerance": -1}, 422),
        ({"fingerprint": "x", "project_id": 1, "reason": "r" * 501}, 422),
        ({"fingerprint": "x", "project_id": 1, "accepted_value": 3}, 422),  # server measures
    ],
)
def test_api_rejects_bad_requests(client: TestClient, body: dict[str, object], status: int) -> None:
    assert client.post("/api/suppressions", json=body).status_code == status


def test_api_unknown_issue(client: TestClient, music_root: Path) -> None:
    (music_root / "a.als").write_bytes(b.compress(b.live_set(b.track(name="Kick"))))
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]

    response = client.post(
        "/api/suppressions", json={"project_id": project_id, "fingerprint": "phase:main"}
    )
    assert response.status_code == 404
