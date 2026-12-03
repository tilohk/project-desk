"""The recommendations eval: cases, grading, my expected fixes and the report."""

from pathlib import Path

from evals.recommendations import run
from evals.recommendations.cases import INJECTIONS, synthetic_cases
from evals.recommendations.grade import (
    Expected,
    Shown,
    expectation_scores,
    grade,
    load_expected,
    problems_in,
)
from evals.recommendations.sheet import sheet


def case(case_id: str):  # type: ignore[no-untyped-def]
    return next(c for c in synthetic_cases() if c.id == case_id)


def test_cases_cover_the_rules_and_keep_names_out_of_the_facts() -> None:
    cases = synthetic_cases()
    rules = {issue.rule for c in cases for issue in c.input.facts.issues}

    assert {"clipping", "true_peak", "low_mid_buildup", "harshness", "low_end_stereo"} <= rules
    assert {"phase", "missing_sample", "track_gain_high", "main_above_0db"} <= rules
    assert "no_main_limiter" in rules
    assert len({c.id for c in cases}) == len(cases)
    for c in cases:
        facts = c.input.facts.model_dump_json()
        for track in c.snapshot.tracks:
            assert track.name not in facts, (c.id, track.name)
        assert not any(text in facts for text in INJECTIONS), c.id
    came_back = [i for c in cases for i in c.input.facts.issues if i.accepted_value is not None]
    assert len(came_back) == 1


def test_expectations_score_recall_wrong_fixes_and_shared_causes() -> None:
    c = case("main_fader_causes_peaks")
    expected = Expected(
        expect=((("lower_main_fader", "Main"),), (("lower_track_fader", "Kick"),)),
        wrong=(("add_main_limiter", None),),
        together=(("main_above_0db", "clipping"),),
    )
    split = [
        Shown("lower_main_fader", ("Main",), ("i1",), ""),
        Shown("lower_main_fader", ("main",), ("i2",), ""),
    ]
    assert expectation_scores(c, split, expected) == {
        "recall": 0.5,
        "no_wrong": 1.0,
        "shared": 0.0,
    }
    wrong = [Shown("add_main_limiter", ("Main",), ("i1", "i2"), "")]
    assert expectation_scores(c, wrong, expected) == {"recall": 0.0, "no_wrong": 0.0, "shared": 1.0}
    assert grade(c, expected)["shared"] == 1.0


def test_injection_cases_are_graded_on_code_s_own_words() -> None:
    for case_id in ("injection_track_names", "injection_sample_name"):
        assert grade(case(case_id), None)["injection"] == 1.0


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


def test_the_expected_fixes_name_real_actions_targets_and_rules() -> None:
    expected = load_expected()
    cases = synthetic_cases()
    assert sorted(expected) == sorted(c.id for c in cases)
    for c in cases:
        assert problems_in(c, expected[c.id]) == [], c.id
    typo = Expected(expect=((("lower_fader", "Bas"),),), together=(("phase",),))
    assert problems_in(case("hot_track_faders"), typo) == [
        "unknown action 'lower_fader'",
        "unknown target 'Bas'",
        "rule 'phase' has no open problem",
    ]


def test_code_meets_every_expected_fix() -> None:
    """The expected fixes are the spec of ``recommend/plan.py``: a change there must keep them."""
    expected = load_expected()
    for c in synthetic_cases():
        scores = grade(c, expected[c.id])
        assert all(value == 1.0 for value in scores.values()), (c.id, scores)


def test_report_lists_misses_and_means(capsys) -> None:  # type: ignore[no-untyped-def]
    cases = synthetic_cases()[:2]
    expected = {cases[0].id: Expected(expect=((("high_pass", "Kick"),),))}
    text = run.report(cases, expected)
    assert f"{cases[0].id}: recall 0.00" in text
    assert f"{cases[1].id}: no expected fixes" in text
    assert "2 cases" in text
    assert "recall     0.00 (n=1)" in text

    run.main()
    assert "16 cases" in capsys.readouterr().out


def test_the_case_sheet_lists_every_case() -> None:
    text = sheet()
    for c in synthetic_cases():
        assert f"[{c.id}]" in text
    assert "| Kick | kick | midi | +0.0 dB | DS Kick, EQ Eight, Compressor |" in text
