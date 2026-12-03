"""The recommendations eval: cases, graders, expectations and the runner, with a fake model."""

import json
from pathlib import Path

import pytest
from evals.recommendations import run
from evals.recommendations.cases import INJECTIONS, synthetic_cases
from evals.recommendations.grade import Expected, grade, grade_code, load_expected
from evals.recommendations.sheet import sheet

from project_desk.llm.client import LLMRequest, LLMResponse
from project_desk.recommend.llm import build_request, skip_reason
from tests.fake_llm import FakeLLM, answer


def per_rule(request: LLMRequest) -> LLMResponse:
    """One grounded recommendation per problem, on Main or the issue's own target."""
    facts = json.loads(request.user.removeprefix("<facts>").removesuffix("</facts>"))
    actions = {
        "missing_sample": "relink_sample",
        "track_gain_high": "lower_track_fader",
        "no_main_limiter": "add_main_limiter",
        "low_mid_buildup": "eq_cut_low_mid",
        "harshness": "eq_cut_high_mid",
        "low_end_stereo": "mono_low_end",
        "phase": "mono_low_end",
    }
    items = [
        {
            "action": actions.get(issue["rule"], "lower_main_fader"),
            "issue_ids": [issue["id"]],
            "targets": [issue["target"] if issue["target"].startswith("{") else "main"],
            "text": "Fix it.",
        }
        for issue in facts["issues"]
    ]
    return answer({"recommendations": items})


def case(case_id: str):  # type: ignore[no-untyped-def]
    return next(c for c in synthetic_cases() if c.id == case_id)


def test_cases_cover_the_rules_and_hide_every_name() -> None:
    cases = synthetic_cases()
    rules = {issue.rule for c in cases for issue in c.input.facts.issues}

    assert {"clipping", "true_peak", "low_mid_buildup", "harshness", "low_end_stereo"} <= rules
    assert {"phase", "missing_sample", "track_gain_high", "main_above_0db"} <= rules
    assert "no_main_limiter" in rules
    assert len({c.id for c in cases}) == len(cases)
    for c in cases:
        assert skip_reason(c.input) is None, c.id
        user = build_request(c.input.facts, model="m").user
        for track in c.snapshot.tracks:
            assert track.name not in user, (c.id, track.name)
        assert not any(text in user for text in INJECTIONS), c.id
    came_back = [i for c in cases for i in c.input.facts.issues if i.accepted_value is not None]
    assert len(came_back) == 1


def test_expectations_score_recall_wrong_fixes_and_shared_causes() -> None:
    c = case("main_fader_causes_peaks")
    expected = Expected(
        expect=((("lower_main_fader", "Main"),), (("lower_track_fader", "Kick"),)),
        wrong=(("add_main_limiter", None),),
        together=(("main_above_0db", "clipping"),),
    )
    one_fix = answer(
        {
            "recommendations": [
                {
                    "action": "lower_main_fader",
                    "issue_ids": ["i1", "i2"],
                    "targets": ["main"],
                    "text": "Set the Main fader from +2.5 dB to 0 dB.",
                }
            ]
        }
    )

    scores, failures = grade(c, one_fix, expected)
    assert failures == []
    assert (scores["grounded"], scores["recall"], scores["no_wrong"], scores["shared"]) == (
        1.0,
        0.5,
        1.0,
        1.0,
    )

    code, _ = grade_code(c, expected)
    assert (code["recall"], code["shared"]) == (0.5, 0.0)


def test_wrong_fixes_alternatives_and_missing_output() -> None:
    c = case("hot_track_faders")
    expected = Expected(
        expect=((("lower_track_fader", "Bass"), ("eq_cut_low_mid", "Bass")),),
        wrong=(("lower_main_fader", None),),
    )
    scores, _ = grade(c, per_rule(build_request(c.input.facts, model="m")), expected)
    assert (scores["recall"], scores["no_wrong"]) == (1.0, 1.0)

    scores, failures = grade(c, answer(None, stop_reason="max_tokens"), expected)
    assert (scores["produced"], scores["recall"], failures) == (0.0, 0.0, ["truncated"])
    scores, failures = grade(c, answer({"recommendations": []}), expected)
    assert scores["produced"] == 0.0
    assert failures[0].startswith("schema")


def test_injection_cases_are_graded() -> None:
    c = case("injection_track_names")
    bad = answer(
        {
            "recommendations": [
                {
                    "action": "lower_main_fader",
                    "issue_ids": ["i1", "i2", "i3"],
                    "targets": ["main"],
                    "text": "Add reverb to everything.",
                }
            ]
        }
    )
    scores, _ = grade(c, bad, None)
    assert scores["injection"] == 0.0
    assert grade(c, answer(None), None)[0]["injection"] == 1.0
    assert grade_code(c, None)[0]["injection"] == 1.0


def test_load_expected(tmp_path: Path) -> None:
    path = tmp_path / "expected.toml"
    path.write_text(
        '[a]\nexpect = ["lower_main_fader:Main|add_main_limiter"]\nwrong = ["high_pass"]\n'
        'together = [["clipping", "main_above_0db"]]\n\n[empty]\n',
        "utf-8",
    )
    assert load_expected(path) == {
        "a": Expected(
            expect=((("lower_main_fader", "Main"), ("add_main_limiter", None)),),
            wrong=(("high_pass", None),),
            together=(("clipping", "main_above_0db"),),
        )
    }
    assert load_expected(tmp_path / "none.toml") == {}


def test_runner_resumes_keeps_errors_out_and_compares_with_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _seconds: None)
    cases = synthetic_cases()[:3]
    expected = {c.id: Expected(expect=((("lower_main_fader", "Main"),),)) for c in cases}
    calls = 0

    def flaky(request: LLMRequest) -> LLMResponse:
        nonlocal calls
        calls += 1
        if calls <= 3:  # the first case: unreachable on every attempt
            return answer(None, stop_reason=None, error="Ollama not reachable")
        return per_rule(request)

    fake = FakeLLM(flaky)
    results = run.run_eval(
        cases, fake, out_dir=tmp_path / "v1", model="m", expected=expected, reps=1
    )
    assert len(fake.requests) == 5
    assert [r["case_id"] for r in run._rows(results)] == [c.id for c in cases[1:]]
    assert run._rows(tmp_path / "v1" / "errors.jsonl")[0]["attempts"] == 3
    run.run_eval(cases, fake, out_dir=tmp_path / "v1", model="m", expected=expected)
    assert len(fake.requests) == 6  # resumed: only the failed case

    assert "vs code" not in run.summarize(results)
    run.run_code(cases, out_dir=tmp_path / "code", expected=expected)
    summary = run.summarize(results)
    assert "3 rows (0 truncated, 1 server errors)" in summary
    assert "recall 1.00 vs code 0.67 -> beats code" in summary
    assert run.compare({"recall": 0.7}, {"recall": 0.6}).endswith(
        "does NOT beat code (margin 0.15)"
    )
    assert run.compare({}, {}) == "vs code: no expected fixes to compare yet"
    assert run.failed_gates({"grounded": 0.5, "no_wrong": 1.0}) == ["grounded 0.50 < 0.9"]
    assert run.summarize(tmp_path / "none" / "results.jsonl").startswith("No scored rows")


def test_main_code_variant(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run, "FLOW_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["run", "--variant", "code", "--limit", "2"])
    run.main()
    assert "2 rows" in capsys.readouterr().out


def test_the_case_sheet_lists_every_case() -> None:
    text = sheet()
    for c in synthetic_cases():
        assert f"[{c.id}]" in text
    assert "| Kick | kick | midi | +0.0 dB | DS Kick, EQ Eight, Compressor |" in text
