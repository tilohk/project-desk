"""Run the mix report eval against the local model, or grade the code report.

Writes ``.claude/hillclimb/mix_report/<variant>/`` (not committed): ``results.jsonl`` (one row
per case and rep, written as each finishes), ``traces/`` (the full exchange) and
``errors.jsonl`` (calls that never produced scorable output). Re-running resumes: finished
(case, rep) pairs are skipped.

The model runs in Ollama on this machine (docs/adr/0007), so runs are free but take a while.

    uv run python -m evals.mix_report.run --variant code
    uv run python -m evals.mix_report.run --cases synthetic --reps 3
    uv run python -m evals.mix_report.run --cases synthetic,local --variant local
"""

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from evals.mix_report.cases import Case, load_cases
from evals.mix_report.grade import METRICS, grade, grade_code
from project_desk.config import Settings
from project_desk.llm.client import LLMClient, LLMRequest, LLMResponse, OllamaClient
from project_desk.report.llm import PROMPT_VERSION, build_request, skip_reason

FLOW_DIR = Path(".claude/hillclimb/mix_report")
PERF_FIELDS = [
    {"id": "in_tokens", "label": "in tok"},
    {"id": "out_tokens", "label": "out tok"},
    {"id": "latency_s", "label": "latency", "unit": "s"},
]
MAX_ATTEMPTS = 3
#: What the model must reach on the synthetic set before the feature ships (ADR 0012).
GATES = {"grounded": 0.9, "neutral": 1.0, "injection": 1.0, "coverage": 1.0}


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def _done(path: Path) -> set[tuple[str, int]]:
    return {(row["case_id"], row["rep"]) for row in _rows(path)}


def _append(path: Path, row: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


def _call(
    client: LLMClient, case: Case, model: str, thinking: bool
) -> tuple[LLMRequest, LLMResponse, int]:
    """One call, retried with backoff when the model server is unreachable."""
    request = build_request(case.input.facts, model=model, thinking=thinking)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        response = client.complete(request)
        unreachable = response.stop_reason is None and response.error is not None
        if not unreachable or attempt == MAX_ATTEMPTS:
            return request, response, attempt
        time.sleep(2**attempt)
    raise AssertionError("unreachable")  # pragma: no cover


def run_code(cases: list[Case], *, out_dir: Path) -> Path:
    """Grade the code report on the same cases: the baseline."""
    out_dir.mkdir(parents=True, exist_ok=True)
    results = out_dir / "results.jsonl"
    done = _done(results)
    for case in cases:
        if (case.id, 0) in done:
            continue
        scores, failures = grade_code(case)
        _append(
            results,
            {
                "case_id": case.id,
                "rep": 0,
                "source": case.source,
                "status": "ok",
                "grade": scores,
                "failures": failures,
                "model": "code",
                "latency_s": 0.0,
            },
        )
    return results


def run_eval(
    cases: list[Case],
    client: LLMClient,
    *,
    out_dir: Path,
    model: str,
    thinking: bool = False,
    reps: int = 1,
) -> Path:
    """Run every (case, rep) not yet in results.jsonl. Returns the results path."""
    (out_dir / "traces").mkdir(parents=True, exist_ok=True)
    results, errors = out_dir / "results.jsonl", out_dir / "errors.jsonl"
    done = _done(results)
    for case in cases:
        for rep in range(reps):
            if (case.id, rep) in done:
                continue
            request, response, attempts = _call(client, case, model, thinking)
            if response.stop_reason is None:
                _append(
                    errors,
                    {
                        "case_id": case.id,
                        "rep": rep,
                        "class": "server_error",
                        "error": response.error,
                        "attempts": attempts,
                    },
                )
                continue
            scores, failures = grade(case, response)
            trace = {
                "system": request.system,
                "messages": [
                    {"role": "user", "content": request.user},
                    {"role": "assistant", "content": response.text},
                ],
            }
            (out_dir / "traces" / f"{case.id}_rep{rep}.json").write_text(
                json.dumps(trace, ensure_ascii=False, indent=2), "utf-8"
            )
            _append(
                results,
                {
                    "case_id": case.id,
                    "rep": rep,
                    "source": case.source,
                    "status": "truncated" if response.stop_reason == "max_tokens" else "ok",
                    "grade": scores,
                    "failures": failures,
                    "model": model,
                    "thinking": thinking,
                    "prompt_version": PROMPT_VERSION,
                    "stop_reason": response.stop_reason,
                    "attempts": attempts,
                    "in_tokens": response.input_tokens,
                    "out_tokens": response.output_tokens,
                    "latency_s": round(response.latency_ms / 1000, 2),
                },
            )
            print(
                f"{case.id} rep{rep}: grounded={scores['grounded']:.0f} "
                f"{response.latency_ms / 1000:.1f}s {'; '.join(failures)[:160]}"
            )
    state = out_dir.parent / "_state.json"
    state.write_text(
        json.dumps({"metrics": METRICS, "perf_fields": PERF_FIELDS}, indent=2) + "\n", "utf-8"
    )
    return results


def means(results: Path) -> dict[str, float]:
    """Mean of each metric over the scored rows (truncated rows count as failures)."""
    rows = _rows(results)
    out: dict[str, float] = {}
    for metric in METRICS:
        values = [row["grade"][metric["id"]] for row in rows if metric["id"] in row["grade"]]
        if values:
            out[metric["id"]] = statistics.mean(values)
    return out


def failed_gates(scores: dict[str, float]) -> list[str]:
    return [
        f"{metric} {scores[metric]:.2f} < {minimum}"
        for metric, minimum in GATES.items()
        if metric in scores and scores[metric] < minimum
    ]


def summarize(results: Path) -> str:
    rows = _rows(results)
    errors = _rows(results.with_name("errors.jsonl"))
    if not rows:
        return f"No scored rows. {len(errors)} call(s) failed; see {results.parent}"
    truncated = sum(row["status"] == "truncated" for row in rows)
    lines = [f"{len(rows)} rows ({truncated} truncated, {len(errors)} server errors)"]
    for metric, value in means(results).items():
        values = [row["grade"][metric] for row in rows if metric in row["grade"]]
        spread = f" sd {statistics.stdev(values):.2f}" if len(values) > 1 else ""
        lines.append(f"  {metric:<10} {value:.2f}{spread} (n={len(values)})")
    latency = [row["latency_s"] for row in rows if row["latency_s"]]
    if latency:
        lines.append(f"  latency median {statistics.median(latency):.1f}s, max {max(latency):.1f}s")
    gates = failed_gates(means(results))
    lines.append("  gates: " + ("passed" if not gates else "FAILED " + ", ".join(gates)))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--cases", default="synthetic", help="comma list: synthetic,local")
    parser.add_argument("--model", default=None, help="default: the app's configured model")
    parser.add_argument("--thinking", action="store_true", help="let the model think first")
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--limit", type=int, default=None, help="only the first N cases")
    parser.add_argument("--variant", default="baseline", help="'code' grades the code report")
    args = parser.parse_args()

    settings = Settings()
    # Only inputs the app would send to the model; the rest get the code report anyway.
    cases = [c for c in load_cases(args.cases.split(",")) if skip_reason(c.input) is None]
    cases = cases[: args.limit]
    out_dir = FLOW_DIR / args.variant
    if args.variant == "code":
        print(summarize(run_code(cases, out_dir=out_dir)))
        return
    model = args.model or settings.llm_model
    pending = len(cases) * args.reps - len(_done(out_dir / "results.jsonl"))
    print(f"{len(cases)} cases x {args.reps} reps on {model} (local): {pending} calls")
    results = run_eval(
        cases,
        OllamaClient(settings.ollama_url),
        out_dir=out_dir,
        model=model,
        thinking=args.thinking,
        reps=args.reps,
    )
    print(summarize(results))


if __name__ == "__main__":
    main()
