"""The report on a project's open issues (ADR 0012)."""

import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from project_desk.checks import Issue, Severity
from project_desk.db.models import SuppressionRule
from project_desk.recordings import RecordingImporter
from project_desk.review import OpenIssue, report_order
from tests import als_builder as b
from tests.synthetic_audio import noise, seconds, write_take


def issue(rule: str, severity: Severity) -> Issue:
    return Issue(rule=rule, severity=severity, message=rule, target="t", target_id="t")


def test_report_order_is_severity_then_take_then_rule() -> None:
    issues = [
        OpenIssue(issue("loudness", Severity.INFO), "take"),
        OpenIssue(issue("track_gain_high", Severity.WARNING), "set"),
        OpenIssue(issue("true_peak", Severity.WARNING), "take"),
        OpenIssue(issue("clipping", Severity.WARNING), "take"),
        OpenIssue(issue("missing_sample", Severity.ERROR), "set"),
        OpenIssue(issue("unknown", Severity.WARNING), "set"),
    ]

    assert [(o.issue.rule, o.source) for o in report_order(issues)] == [
        ("missing_sample", "set"),
        ("clipping", "take"),
        ("true_peak", "take"),
        ("track_gain_high", "set"),
        ("unknown", "set"),
        ("loudness", "take"),
    ]


@pytest.fixture
def project(client: TestClient, music_root: Path) -> tuple[TestClient, int, int]:
    """A project with a track fader at +6 dB, and a clipped take recorded after the save."""
    path = music_root / "song.als"
    tracks = b.track(name="Bass", volume=2.0, arrangement=b.clip("A", 0, 16))
    path.write_bytes(b.compress(b.live_set(tracks)))
    saved = time.time() - 600
    os.utime(path, (saved, saved))
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]

    importer: RecordingImporter = client.app.state.recording_importer  # type: ignore[attr-defined]
    importer.inbox.mkdir(exist_ok=True)
    take = noise(3, -20)
    take[seconds(1) : seconds(1) + 50] = 1.0
    started = datetime.fromtimestamp(saved, UTC) + timedelta(minutes=5)
    result = importer.ingest(write_take(importer.inbox, take, started_at=started))
    assert result.recording_id is not None
    return client, project_id, result.recording_id


def test_api_report_lists_the_save_and_the_take(project: tuple[TestClient, int, int]) -> None:
    client, project_id, recording_id = project

    report = client.get(f"/api/projects/{project_id}/report").json()

    assert [(i["source"], i["issue"]["rule"]) for i in report["issues"]] == [
        ("take", "clipping"),
        ("set", "track_gain_high"),
    ]
    assert report["recording_id"] == recording_id
    assert report["version_id"] is not None
    assert all(i["accepted_value"] is None for i in report["issues"])


def test_api_suppressed_issues_never_appear_and_worse_ones_come_back(
    project: tuple[TestClient, int, int],
) -> None:
    client, project_id, recording_id = project
    accepted = client.post(
        "/api/suppressions", json={"recording_id": recording_id, "fingerprint": "clipping:main"}
    ).json()

    report = client.get(f"/api/projects/{project_id}/report").json()
    assert [i["issue"]["rule"] for i in report["issues"]] == ["track_gain_high"]

    # Accepted at a fraction of today's value: the take is now clearly worse than accepted.
    client.delete(f"/api/suppressions/{accepted['id']}")
    client.post(
        "/api/suppressions", json={"recording_id": recording_id, "fingerprint": "clipping:main"}
    )
    factory = client.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as session, session.begin():
        rule = session.query(SuppressionRule).one()
        rule.accepted_value = 10

    report = client.get(f"/api/projects/{project_id}/report").json()
    assert [(i["issue"]["rule"], i["accepted_value"]) for i in report["issues"]] == [
        ("clipping", 10),
        ("track_gain_high", None),
    ]


def test_api_report_without_issues(client: TestClient, music_root: Path) -> None:
    tracks = b.track(name="Kick", arrangement=b.clip("A", 0, 16))
    (music_root / "a.als").write_bytes(b.compress(b.live_set(tracks)))
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]

    report = client.get(f"/api/projects/{project_id}/report").json()

    assert report == {"issues": [], "recording_id": None, "version_id": report["version_id"]}
    assert client.get("/api/projects/999/report").status_code == 404
