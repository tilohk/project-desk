from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from project_desk.als import (
    Clip,
    Device,
    DeviceKind,
    LiveSetSnapshot,
    MainTrack,
    Sample,
    Track,
    TrackKind,
)
from project_desk.checks import RULES, CheckContext, Issue, Severity, run_checks
from project_desk.db.models import Project
from tests import als_builder as b

CLIP = (Clip(name="a", start_beats=0, end_beats=16),)


def track(
    track_id: str = "1",
    name: str = "Kick",
    *,
    kind: TrackKind = TrackKind.AUDIO,
    volume_db: float | None = 0.0,
    enabled: bool = True,
    clips: tuple[Clip, ...] = CLIP,
    session_clips: int = 0,
) -> Track:
    return Track(
        id=track_id,
        kind=kind,
        name=name,
        volume_db=volume_db,
        enabled=enabled,
        arrangement_clips=clips,
        session_clip_count=session_clips,
    )


def native(name: str, *, enabled: bool = True, children: tuple[Device, ...] = ()) -> Device:
    return Device(kind=DeviceKind.NATIVE, name=name, enabled=enabled, children=children)


def plugin(name: str) -> Device:
    return Device(kind=DeviceKind.PLUGIN, name=name, plugin_format="vst3", enabled=True)


def check(
    snapshot: LiveSetSnapshot,
    *,
    status: str = "idea",
    files: set[str] | None = None,
    rule: str | None = None,
) -> list[Issue]:
    existing = files or set()
    ctx = CheckContext(
        snapshot=snapshot,
        project_folder=Path("/music/song"),
        status=status,
        file_exists=existing.__contains__,
    )
    issues = run_checks(ctx)
    return [i for i in issues if rule is None or i.rule == rule]


def test_a_clean_set_has_no_issues() -> None:
    snapshot = LiveSetSnapshot(
        tracks=(track(),), main=MainTrack(volume_db=0.0, devices=(native("Limiter"),))
    )

    assert check(snapshot, status="done") == []


# missing_sample


def test_missing_samples_are_errors_and_relative_paths_count() -> None:
    snapshot = LiveSetSnapshot(
        samples=(
            Sample(path="/old/place/kick.wav", relative_path="Samples/kick.wav"),
            Sample(path="/abs/snare.wav"),
            Sample(path="/gone/hat.wav", relative_path="Samples/hat.wav"),
            Sample(path="/gone/hat.wav", relative_path="Samples/hat.wav"),  # listed twice
            Sample(path="Samples/Recorded/take.wav"),  # relative to the project folder
        )
    )
    files = {
        "/music/song/Samples/kick.wav",
        "/abs/snare.wav",
        "/music/song/Samples/Recorded/take.wav",
    }

    issues = check(snapshot, files=files, rule="missing_sample")

    assert [(i.severity, i.message, i.target_id) for i in issues] == [
        (Severity.ERROR, "Sample file not found: hat.wav", "/gone/hat.wav")
    ]


def test_real_file_checks_only_look_at_the_disk(tmp_path: Path) -> None:
    (tmp_path / "kick.wav").write_bytes(b"")
    snapshot = LiveSetSnapshot(
        samples=(Sample(path=str(tmp_path / "kick.wav")), Sample(path="bad\x00path"))
    )

    issues = run_checks(CheckContext(snapshot=snapshot, project_folder=tmp_path))

    assert [i.target_id for i in issues] == ["bad\x00path"]


# main track


def test_main_fader_above_zero_but_not_rounding() -> None:
    loud = LiveSetSnapshot(main=MainTrack(volume_db=2.5, devices=(native("Limiter"),)))
    rounded = LiveSetSnapshot(main=MainTrack(volume_db=0.02))

    [issue] = check(loud, rule="main_above_0db")
    assert (issue.message, issue.value, issue.threshold, issue.unit) == (
        "Main fader is at +2.5 dB.",
        2.5,
        0.0,
        "dB",
    )
    assert check(rounded, rule="main_above_0db") == []
    assert check(LiveSetSnapshot(main=MainTrack(volume_db=None)), rule="main_above_0db") == []


@pytest.mark.parametrize(
    ("devices", "flagged"),
    [
        ((), True),
        ((native("Eq8"), native("Limiter")), False),
        ((native("Limiter", enabled=False),), True),
        (
            (
                Device(
                    kind=DeviceKind.RACK,
                    name="AudioEffectGroupDevice",
                    children=(native("Limiter"),),
                ),
            ),
            False,
        ),
        ((plugin("FabFilter Pro-L 2"),), False),
        ((plugin("Ozone 11 Elements"),), False),
        ((plugin("KClip 3"),), False),
        ((plugin("TDR Prism"),), True),
    ],
)
def test_main_limiter_is_required_when_mixing(devices: tuple[Device, ...], flagged: bool) -> None:
    snapshot = LiveSetSnapshot(main=MainTrack(volume_db=0.0, devices=devices))

    assert bool(check(snapshot, status="mixing", rule="no_main_limiter")) is flagged


@pytest.mark.parametrize("status", ["idea", "in_progress"])
def test_sketches_are_not_asked_for_a_limiter(status: str) -> None:
    assert check(LiveSetSnapshot(), status=status, rule="no_main_limiter") == []


# tracks


def test_track_faders() -> None:
    snapshot = LiveSetSnapshot(
        tracks=(
            track("1", "Kick", volume_db=3.0),
            track("2", "Bass", volume_db=0.02),
            track("3", "Pad", volume_db=-55.0),
            track("4", "FX", volume_db=-55.0, clips=()),
            track("5", "Vox", volume_db=-55.0, enabled=False),
            track("6", "Hat", volume_db=None),
        )
    )

    assert [(i.rule, i.target, i.message) for i in check(snapshot)] == [
        ("track_gain_high", "'Kick'", "Fader on 'Kick' is at +3.0 dB."),
        ("track_nearly_silent", "'Pad'", "Fader on 'Pad' is at -55.0 dB."),
        ("track_off", "'Vox'", "'Vox' is switched off."),
        ("empty_track", "'FX'", "'FX' has no clips."),
    ]


def test_switched_off_and_empty_tracks() -> None:
    snapshot = LiveSetSnapshot(
        tracks=(
            track("1", "Alt Bass", enabled=False),
            track("2", "Old Idea", enabled=False, clips=()),
            track("3", "Jam", clips=(), session_clips=3),
            track("4", "Drums", kind=TrackKind.GROUP, clips=()),
            track("5", "A-Reverb", kind=TrackKind.RETURN, clips=()),
        )
    )

    assert [(i.rule, i.target_id) for i in check(snapshot)] == [
        ("track_off", "1"),
        ("empty_track", "2"),
    ]


# engine


def test_issues_are_sorted_by_severity_and_fingerprints_are_stable() -> None:
    snapshot = LiveSetSnapshot(
        tracks=(track("7", "Kick", volume_db=3.0, enabled=False),),
        samples=(Sample(path="/gone/a.wav"),),
    )

    issues = check(snapshot)

    assert [i.severity for i in issues] == [Severity.ERROR, Severity.WARNING, Severity.INFO]
    assert [i.fingerprint for i in issues] == [
        "missing_sample:/gone/a.wav",
        "track_gain_high:7",
        "track_off:7",
    ]
    # Renaming a track keeps its fingerprint (the id is stable across saves).
    renamed = snapshot.model_copy(
        update={"tracks": (track("7", "Kick 2", volume_db=3.0, enabled=False),)}
    )
    assert [i.fingerprint for i in check(renamed)] == [i.fingerprint for i in issues]


def test_every_rule_is_documented_once() -> None:
    ids = [rule.id for rule in RULES]

    assert len(ids) == len(set(ids))
    assert all(rule.title and rule.description for rule in RULES)


# API


def test_api_checks_the_latest_version(client: TestClient, music_root: Path) -> None:
    path = music_root / "song.als"
    tracks = b.track(name="Kick", volume=2.0, arrangement=b.clip("A", 0, 16)) + b.track(
        track_id="2", name="Empty"
    )
    path.write_bytes(b.compress(b.live_set(tracks)))
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]

    body = client.get(f"/api/projects/{project_id}/issues").json()

    assert [(i["rule"], i["message"], i["fingerprint"]) for i in body["issues"]] == [
        ("track_gain_high", "Fader on 'Kick' is at +6.0 dB.", "track_gain_high:1"),
        ("empty_track", "'Empty' has no clips.", "empty_track:2"),
    ]
    assert body["version_id"] is not None
    assert [r["id"] for r in body["rules"]][:2] == ["missing_sample", "main_above_0db"]
    assert client.get("/api/projects/999/issues").status_code == 404


def test_api_project_without_versions(client: TestClient) -> None:
    factory: sessionmaker[Session] = client.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as session, session.begin():
        project = Project(path="/music/x.als", name="x", folder="/music")
        session.add(project)
        session.flush()
        project_id = project.id

    body = client.get(f"/api/projects/{project_id}/issues").json()

    assert (body["version_id"], body["issues"]) == (None, [])
