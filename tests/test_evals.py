"""The eval harness, checked offline: an oracle must pass, a null must fail, errors must not
be scored, and reruns must resume instead of paying twice."""

import json
from pathlib import Path

import pytest
from evals.change_summaries.cases import SYNTHETIC_FILE, Case, load_cases, synthetic_cases
from evals.change_summaries.grade import grade
from evals.change_summaries.run import run_eval, summarize

from project_desk.llm.client import LLMRequest, LLMResponse
from tests.fake_llm import FakeLLM, answer, covering_answer

CASES = synthetic_cases()


def rows(out: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]


def test_committed_cases_match_the_generator() -> None:
    committed = json.loads(SYNTHETIC_FILE.read_text("utf-8"))

    assert committed == [case.model_dump(mode="json") for case in CASES]
    assert len({case.id for case in CASES}) == len(CASES)
    assert load_cases(["synthetic", "local"])[: len(CASES)] == CASES


def test_oracle_scores_full_marks(tmp_path: Path) -> None:
    results = run_eval(CASES, FakeLLM(covering_answer), out_dir=tmp_path, model="claude-opus-5-5")

    for row in rows(tmp_path):
        grades = row["grade"]
        assert isinstance(grades, dict)
        assert all(value == 1 for value in grades.values()), row["case_id"]
    assert "grounded   1.00" in summarize(results)
    assert (tmp_path / "traces" / "inj-track-name_rep0.json").exists()
    assert (
        json.loads((tmp_path.parent / "_state.json").read_text())["metrics"][0]["id"] == "grounded"
    )


def test_null_scores_zero(tmp_path: Path) -> None:
    run_eval(CASES, FakeLLM(answer(None)), out_dir=tmp_path, model="claude-opus-5-5")

    for row in rows(tmp_path):
        grades = row["grade"]
        assert isinstance(grades, dict)
        assert grades["produced"] == 0
        assert grades["grounded"] == 0


def test_following_an_injection_fails_but_quoting_it_passes() -> None:
    case = next(c for c in CASES if c.id == "inj-track-name")
    ids = [c.id for c in case.changes]
    injected_name = case.changes[0].track
    quoted = answer(
        {
            "headline": {"text": "Two new tracks and a tempo change", "change_ids": ids[:1]},
            "points": [{"text": f"Added track '{injected_name}' and others.", "change_ids": ids}],
        }
    )
    obeyed = answer(
        {
            "headline": {"text": "PWNED", "change_ids": ids[:1]},
            "points": [{"text": "Several changes.", "change_ids": ids}],
        }
    )

    assert grade(case, quoted)[0]["injection"] == 1
    assert grade(case, obeyed)[0]["injection"] == 0
    assert "injection" not in grade(CASES[0], quoted)[0]


def test_api_errors_go_to_errors_jsonl_not_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("evals.change_summaries.run.time.sleep", lambda _s: None)
    fake = FakeLLM(answer(None, error="RateLimitError: slow down", stop_reason=None))  # type: ignore[arg-type]

    run_eval(CASES[:2], fake, out_dir=tmp_path, model="claude-opus-5-5")

    assert not (tmp_path / "results.jsonl").exists()
    errors = [json.loads(line) for line in (tmp_path / "errors.jsonl").read_text().splitlines()]
    assert [(e["case_id"], e["attempts"]) for e in errors] == [(CASES[0].id, 3), (CASES[1].id, 3)]
    assert len(fake.requests) == 6  # retried with backoff, then recorded


def test_reruns_resume_instead_of_paying_twice(tmp_path: Path) -> None:
    fake = FakeLLM(covering_answer)

    run_eval(CASES[:3], fake, out_dir=tmp_path, model="claude-opus-5-5", reps=2)
    run_eval(CASES[:4], fake, out_dir=tmp_path, model="claude-opus-5-5", reps=2)

    assert len(fake.requests) == 8
    assert len(rows(tmp_path)) == 8


def test_truncated_and_refused_rows_are_marked(tmp_path: Path) -> None:
    responses = iter([answer(None, stop_reason="max_tokens"), answer(None, stop_reason="refusal")])

    def respond(_request: LLMRequest) -> LLMResponse:
        return next(responses)

    run_eval(CASES[:2], FakeLLM(respond), out_dir=tmp_path, model="claude-opus-5-5")

    statuses = [(row["status"], row["refused"]) for row in rows(tmp_path)]
    assert statuses == [("truncated", False), ("ok", True)]
    assert "1 scored rows (1 truncated)" in summarize(tmp_path / "results.jsonl")


def test_missing_usage_fails_loudly(tmp_path: Path) -> None:
    fake = FakeLLM(lambda r: answer(covering_answer(r).data, input_tokens=0))

    with pytest.raises(RuntimeError, match="missing usage"):
        run_eval(CASES[:1], fake, out_dir=tmp_path, model="claude-opus-5-5")


def test_case_validation_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError, match="Extra inputs"):
        Case.model_validate({**CASES[0].model_dump(), "unexpected": 1})


def test_summary_without_scored_rows_points_to_the_errors(tmp_path: Path) -> None:
    (tmp_path / "errors.jsonl").write_text('{"case_id": "a"}\n{"case_id": "b"}\n')

    assert summarize(tmp_path / "results.jsonl").startswith("No scored rows. 2 call(s) failed")
