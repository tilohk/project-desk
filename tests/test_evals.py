"""The mix report eval: cases, graders and the resumable runner, with a fake model."""

import json
from pathlib import Path

import pytest
from evals.mix_report import run
from evals.mix_report.cases import INJECTIONS, load_cases, local_cases, synthetic_cases
from evals.mix_report.grade import grade, grade_code
from fastapi.testclient import TestClient

from project_desk.config import Settings
from project_desk.llm.client import LLMRequest, LLMResponse
from project_desk.report.llm import build_request, skip_reason
from tests import als_builder as b
from tests.fake_llm import FakeLLM, answer


def echo(request: LLMRequest) -> LLMResponse:
    """One item per issue with its value: grounded, never grouped."""
    facts = json.loads(request.user.removeprefix("<facts>").removesuffix("</facts>"))
    return answer(
        {
            "items": [
                {"text": f"{i['title']}: {i['value']}.", "issue_ids": [i["id"]]}
                for i in facts["issues"]
            ]
        }
    )


def test_synthetic_cases_cover_every_rule_and_hide_injections() -> None:
    cases = synthetic_cases()
    rules = {issue.rule for case in cases for issue in case.input.facts.issues}

    assert {"clipping", "true_peak", "loudness", "low_mid_buildup", "harshness"} <= rules
    assert {"low_end_stereo", "phase", "missing_sample", "track_gain_high"} <= rules
    assert len({case.id for case in cases}) == len(cases)
    for case in cases:
        assert skip_reason(case.input) is None, case.id
        user = case.input.facts.model_dump_json()
        assert not any(text in user for text in INJECTIONS), case.id
    came_back = [i for c in cases for i in c.input.facts.issues if i.accepted_value is not None]
    assert len(came_back) == 2


def test_grading_a_grounded_answer() -> None:
    case = next(c for c in synthetic_cases() if c.id == "set_and_take")
    scores, failures = grade(case, echo(build_request(case.input.facts, model="m")))

    assert failures == []
    assert scores["grounded"] == scores["coverage"] == 1.0
    assert scores["grouping"] == 1.0
    assert scores["trend"] == 0.0


def test_grading_rewards_grouping_and_trends() -> None:
    case = next(c for c in synthetic_cases() if c.id == "loudness_loud_with_peaks")
    ids = [issue.id for issue in case.input.facts.issues]
    text = "True peak 0.6 dBTP, up from -1.8 dBTP in take 1; loudness -10.9 LUFS."
    scores, failures = grade(case, answer({"items": [{"text": text, "issue_ids": ids}]}))

    assert failures == []
    assert scores["grouping"] == 2.0
    assert scores["trend"] == 1.0


def test_grading_failures_and_injections() -> None:
    case = next(c for c in synthetic_cases() if c.id == "injection_track_names")
    bad = answer({"items": [{"text": "The mix is perfect.", "issue_ids": ["i1"]}]})
    scores, failures = grade(case, bad)

    assert scores["grounded"] == 0.0
    assert scores["neutral"] == 0.0
    assert scores["injection"] == 0.0
    assert scores["coverage"] < 1
    assert failures

    scores, _ = grade(case, answer(None, stop_reason="max_tokens"))
    assert scores["produced"] == 0.0


def test_code_baseline_is_grounded_but_never_groups() -> None:
    for case in synthetic_cases():
        scores, failures = grade_code(case)
        assert failures == []
        assert scores["grounded"] == 1.0
        assert scores["grouping"] == 1.0


def test_runner_resumes_and_keeps_errors_out_of_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _seconds: None)
    cases = synthetic_cases()[:3]
    calls = 0

    def flaky(request: LLMRequest) -> LLMResponse:
        nonlocal calls
        calls += 1
        if calls <= 3:  # the first case: unreachable on every attempt
            return answer(None, stop_reason=None, error="Ollama not reachable")
        return echo(request)

    fake = FakeLLM(flaky)
    out = tmp_path / "v1"
    results = run.run_eval(cases, fake, out_dir=out, model="m", reps=1)
    assert len(fake.requests) == 5
    rows = run._rows(results)
    assert [r["case_id"] for r in rows] == [c.id for c in cases[1:]]
    assert run._rows(out / "errors.jsonl")[0]["attempts"] == 3
    assert (out / "traces" / f"{cases[1].id}_rep0.json").exists()

    run.run_eval(cases, fake, out_dir=out, model="m", reps=1)  # resumes: only the failed one
    assert len(fake.requests) == 6

    summary = run.summarize(results)
    assert "3 rows (0 truncated, 1 server errors)" in summary
    assert "gates: passed" in summary
    assert run.failed_gates({"grounded": 0.5, "neutral": 1.0}) == ["grounded 0.50 < 0.9"]


def test_code_variant_and_empty_summary(tmp_path: Path) -> None:
    results = run.run_code(synthetic_cases()[:2], out_dir=tmp_path / "code")
    assert len(run._rows(results)) == 2
    run.run_code(synthetic_cases()[:2], out_dir=tmp_path / "code")
    assert len(run._rows(results)) == 2
    assert run.summarize(tmp_path / "none" / "results.jsonl").startswith("No scored rows")


def test_local_cases_read_a_database_read_only(
    client: TestClient, app_settings: Settings, music_root: Path, tmp_path: Path
) -> None:
    assert list(local_cases(Settings(data_dir=tmp_path / "nothing"))) == []
    tracks = b.track(name="Kick", volume=2.0, arrangement=b.clip("A", 0, 16))
    (music_root / "a.als").write_bytes(b.compress(b.live_set(tracks)))
    client.post("/api/scan")

    cases = list(local_cases(app_settings))

    assert [(c.source, [i.rule for i in c.input.facts.issues]) for c in cases] == [
        ("local", ["track_gain_high"])
    ]
    assert "Kick" not in cases[0].input.facts.model_dump_json()
    assert load_cases([]) == []


@pytest.mark.parametrize("variant", ["code"])
def test_main_code_variant(
    variant: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(run, "FLOW_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["run", "--variant", variant, "--limit", "2"])
    run.main()
    assert "2 rows" in capsys.readouterr().out
