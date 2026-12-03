"""Grade the recommendations written in code against my expected fixes.

    uv run python -m evals.recommendations.run

Prints every case that misses an expected fix, recommends a wrong one or splits a shared
cause, then the mean of each metric. No model is involved, so it runs in a second. The model
runs that removed the LLM part (ADR 0013) are in git history.
"""

import statistics

from evals.recommendations.cases import Case, synthetic_cases
from evals.recommendations.grade import METRICS, Expected, grade, load_expected, problems_in


def report(cases: list[Case], expected: dict[str, Expected]) -> str:
    lines: list[str] = []
    scores_by_metric: dict[str, list[float]] = {m["id"]: [] for m in METRICS}
    for case in cases:
        if case.id not in expected:
            lines.append(f"{case.id}: no expected fixes")
        for problem in problems_in(case, expected[case.id]) if case.id in expected else []:
            lines.append(f"{case.id}: {problem}")
        scores = grade(case, expected.get(case.id))
        for metric, value in scores.items():
            scores_by_metric[metric].append(value)
        missed = {m: v for m, v in scores.items() if v < 1}
        if missed:
            shown = ", ".join(f"{m} {v:.2f}" for m, v in missed.items())
            lines.append(f"{case.id}: {shown}")
    lines.append(f"{len(cases)} cases")
    for metric, values in scores_by_metric.items():
        if values:
            lines.append(f"  {metric:<10} {statistics.fmean(values):.2f} (n={len(values)})")
    return "\n".join(lines)


def main() -> None:
    print(report(synthetic_cases(), load_expected()))


if __name__ == "__main__":
    main()
