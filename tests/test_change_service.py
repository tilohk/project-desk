import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.app import create_app
from project_desk.changes.service import LLMSettings, SummaryWorker, get_changes, summarize_version
from project_desk.config import Settings
from project_desk.db.models import ChangeSummary, LLMRun, LLMRunStatus, ProjectVersion
from project_desk.importer import Importer
from project_desk.llm.client import LLMRequest, LLMResponse
from tests import als_builder as b
from tests.fake_llm import FakeLLM, answer, covering_answer


def write_set(path: Path, track_names: list[str], *, tempo: float, mtime: float) -> None:
    tracks = "".join(
        b.track(track_id=str(i), name=name, devices=b.native("Eq8"))
        for i, name in enumerate(track_names)
    )
    path.write_bytes(b.compress(b.live_set(tracks, main=b.main_track(tempo=tempo))))
    os.utime(path, (mtime, mtime))


@pytest.fixture
def versions(session_factory: sessionmaker[Session], music_root: Path) -> list[int]:
    """Three saves of one set: the second has 5 changes, the third has 1."""
    importer = Importer(session_factory, [music_root])
    path = music_root / "song.als"
    write_set(path, ["Kick"], tempo=120, mtime=1_700_000_000)
    importer.import_set(path)
    write_set(path, ["Kick", "Bass", "Pad", "Lead"], tempo=124, mtime=1_700_000_100)
    importer.import_set(path)
    write_set(path, ["Kick", "Bass", "Pad", "Lead"], tempo=126, mtime=1_700_000_200)
    importer.import_set(path)

    with session_factory() as session:
        return list(session.scalars(select(ProjectVersion.id).order_by(ProjectVersion.saved_at)))


def llm(client: FakeLLM | None, budget: float = 1.0) -> LLMSettings:
    return LLMSettings(
        client=client, model="claude-opus-5-5", effort="low", daily_budget_usd=budget
    )


def runs(factory: sessionmaker[Session]) -> list[LLMRun]:
    with factory() as session:
        return list(session.scalars(select(LLMRun)))


def test_first_version_has_no_changes(
    session_factory: sessionmaker[Session], versions: list[int]
) -> None:
    view = get_changes(session_factory, versions[0], "claude-opus-5-5")

    assert view is not None
    assert (view.previous_version_id, view.changes, view.template) == (None, [], [])


def test_changes_and_template_are_computed_on_request(
    session_factory: sessionmaker[Session], versions: list[int]
) -> None:
    view = get_changes(session_factory, versions[1], "claude-opus-5-5")

    assert view is not None
    assert view.previous_version_id == versions[0]
    assert view.template == [
        "Tempo changed from 120 to 124 BPM.",
        "Added midi track 'Bass'.",
        "Added midi track 'Pad'.",
        "Added midi track 'Lead'.",
    ]
    assert view.summary is None
    assert get_changes(session_factory, 999, "m") is None


def test_summary_is_created_stored_and_reused(
    session_factory: sessionmaker[Session], versions: list[int]
) -> None:
    fake = FakeLLM(lambda request: covering_answer(request, "Tempo and three new tracks"))

    first = summarize_version(session_factory, versions[1], llm(fake))
    second = summarize_version(session_factory, versions[1], llm(fake))

    assert first is not None
    assert first.summary is not None
    assert first.summary["headline"] == "Tempo and three new tracks"
    assert second is not None
    assert second.summary == first.summary
    assert len(fake.requests) == 1  # stored, not generated twice
    [run] = runs(session_factory)
    assert (run.status, run.feature, run.prompt_version) == (
        LLMRunStatus.OK,
        "change_summary",
        "summary-v1",
    )
    assert run.cost_usd == pytest.approx(0.008)
    assert "'Bass'" not in run.input_text  # input is JSON, not template text
    assert '"name": "song"' in run.input_text


def test_small_diffs_and_disabled_llm_make_no_call(
    session_factory: sessionmaker[Session], versions: list[int]
) -> None:
    fake = FakeLLM(covering_answer)

    small = summarize_version(session_factory, versions[2], llm(fake))
    disabled = summarize_version(session_factory, versions[1], llm(None))
    first = summarize_version(session_factory, versions[0], llm(fake))

    assert small is not None
    assert small.reasons == ["fewer than 4 changes"]
    assert disabled is not None
    assert disabled.reasons == ["llm disabled"]
    assert first is not None
    assert first.reasons == []
    assert fake.requests == []
    assert runs(session_factory) == []
    assert summarize_version(session_factory, 999, llm(fake)) is None


def test_rejected_output_is_logged_but_not_stored(
    session_factory: sessionmaker[Session], versions: list[int]
) -> None:
    def invents(request: LLMRequest) -> LLMResponse:
        good = covering_answer(request)
        assert good.data is not None
        good.data["headline"]["text"] = "Tempo up to 130 BPM"
        return good

    view = summarize_version(session_factory, versions[1], llm(FakeLLM(invents)))

    assert view is not None
    assert view.summary is None
    assert view.reasons == ["headline has a number not in its changes: 130"]
    [run] = runs(session_factory)
    assert run.status == LLMRunStatus.FAILED_CHECK
    assert run.check_failures == view.reasons
    with session_factory() as session:
        assert session.scalars(select(ChangeSummary)).all() == []


@pytest.mark.parametrize(
    ("response", "status"),
    [
        (answer(None, stop_reason="refusal"), LLMRunStatus.REFUSAL),
        (answer(None, stop_reason="max_tokens"), LLMRunStatus.TRUNCATED),
        (answer(None, error="RateLimitError: slow down"), LLMRunStatus.ERROR),
    ],
)
def test_failed_calls_are_logged_with_their_status(
    session_factory: sessionmaker[Session],
    versions: list[int],
    response: LLMResponse,
    status: LLMRunStatus,
) -> None:
    summarize_version(session_factory, versions[1], llm(FakeLLM(response)))

    assert [run.status for run in runs(session_factory)] == [status]


def test_budget_stops_calls(session_factory: sessionmaker[Session], versions: list[int]) -> None:
    fake = FakeLLM(covering_answer)

    view = summarize_version(session_factory, versions[1], llm(fake, budget=0.0))

    assert view is not None
    assert view.reasons == ["daily budget reached or unknown model price"]
    assert fake.requests == []


def test_worker_summarizes_new_saves_in_the_background(
    session_factory: sessionmaker[Session], music_root: Path
) -> None:
    done = threading.Event()

    def respond(request: LLMRequest) -> LLMResponse:
        done.set()
        return covering_answer(request, "Background summary")

    worker = SummaryWorker(session_factory, llm(FakeLLM(respond)))
    worker.start()
    importer = Importer(session_factory, [music_root], on_new_save=worker.submit)
    path = music_root / "song.als"
    try:
        write_set(path, ["Kick"], tempo=120, mtime=1_700_000_000)
        importer.import_set(path)  # first import: no summary
        write_set(path, ["Kick", "A", "B", "C"], tempo=121, mtime=1_700_000_100)
        importer.import_set(path)
        assert done.wait(timeout=10)
    finally:
        worker.stop()

    with session_factory() as session:
        assert [s.headline for s in session.scalars(select(ChangeSummary))] == [
            "Background summary"
        ]


def test_worker_survives_errors(session_factory: sessionmaker[Session]) -> None:
    def explode(_request: LLMRequest) -> LLMResponse:
        raise RuntimeError("bug")

    worker = SummaryWorker(session_factory, llm(FakeLLM(explode)))
    worker.start()
    worker.submit(12345)  # unknown version: handled without a call
    worker.stop()


# API


@pytest.fixture
def llm_app(tmp_path: Path, music_root: Path) -> Iterator[tuple[TestClient, FakeLLM]]:
    fake = FakeLLM(lambda request: covering_answer(request, "From the API"))
    settings = Settings(
        data_dir=tmp_path / "data", roots=[music_root], watch=False, llm_enabled=True
    )
    with TestClient(
        create_app(settings, llm_client=fake), base_url="http://127.0.0.1:8765"
    ) as client:
        yield client, fake


def test_api_changes_summary_and_usage(
    llm_app: tuple[TestClient, FakeLLM], music_root: Path
) -> None:
    client, fake = llm_app
    path = music_root / "song.als"
    write_set(path, ["Kick"], tempo=120, mtime=1_700_000_000)
    client.post("/api/scan")
    write_set(path, ["Kick", "Bass", "Pad", "Lead"], tempo=124, mtime=1_700_000_100)
    client.post("/api/scan")
    project_id = client.get("/api/projects").json()[0]["id"]
    newest, oldest = client.get(f"/api/projects/{project_id}/versions").json()

    url = f"/api/versions/{newest['id']}/changes"
    changes = client.get(url).json()
    assert changes["previous_version_id"] == oldest["id"]
    assert [c["kind"] for c in changes["changes"]] == ["tempo_changed"] + ["track_added"] * 3
    assert changes["llm_enabled"] is True

    # The new save is summarized in the background, without asking.
    for _ in range(250):
        if client.get(url).json()["summary"] is not None:
            break
        time.sleep(0.02)
    assert client.get(url).json()["summary"]["headline"] == "From the API"

    # Asking again returns the stored summary instead of a second paid call.
    requested = client.post(f"/api/versions/{newest['id']}/summary").json()
    assert requested["summary"]["model"] == "claude-opus-5-5"
    assert len(fake.requests) == 1

    versions = client.get(f"/api/projects/{project_id}/versions").json()
    assert versions[0]["summary_headline"] == "From the API"
    assert versions[1]["summary_headline"] is None

    usage = client.get("/api/llm/usage").json()
    assert usage["enabled"] is True
    assert usage["runs_today"] == 1
    assert usage["spent_today_usd"] == pytest.approx(0.008)
    assert usage["recent_runs"][0]["status"] == "ok"

    assert client.get("/api/versions/999/changes").status_code == 404
    assert client.post("/api/versions/999/summary").status_code == 404


def test_api_reports_llm_disabled(client: TestClient) -> None:
    usage = client.get("/api/llm/usage").json()

    assert usage == {
        "enabled": False,
        "model": "claude-opus-5-5",
        "daily_budget_usd": 1.0,
        "spent_today_usd": 0.0,
        "runs_today": 0,
        "recent_runs": [],
    }
