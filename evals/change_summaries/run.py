"""Run the change-summary eval against the local model.

Writes ``.claude/hillclimb/change_summaries/<variant>/`` in the layout the eval report expects:
``results.jsonl`` (one row per case and rep, written as each finishes), ``traces/`` (the full
exchange), and ``errors.jsonl`` (calls that never produced scorable output). Re-running resumes:
finished (case, rep) pairs are skipped.

The model runs in Ollama on this machine (docs/adr/0007), so runs are free but take a while.

    uv run python -m evals.change_summaries.run --cases synthetic --limit 5
    uv run python -m evals.change_summaries.run --cases synthetic,local --reps 2
"""

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from evals.change_summaries.cases import Case, load_cases
from evals.change_summaries.grade import METRICS, grade
from project_desk.changes.llm_summary import (
    MAX_CHANGES_FOR_LLM,
    MIN_CHANGES_FOR_LLM,
    PROMPT_VERSION,
    build_request,
)
from project_desk.config import Settings
from project_desk.llm.client import LLMClient, LLMRequest, LLMResponse, OllamaClient

FLOW_DIR = Path(".claude/hillclimb/change_summaries")
PERF_FIELDS = [
    {"id": "in_tokens", "label": "in tok"},
    {"id": "out_tokens", "label": "out tok"},
    {"id": "latency_s", "label": "latency", "unit": "s"},
]
MAX_ATTEMPTS = 3


def _done(path: Path) -> set[tuple[str, int]]:
    if not path.exists():
        return set()
    rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    return {(row["case_id"], row["rep"]) for row in rows}


def _append(path: Path, row: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


def _call(
    client: LLMClient, case: Case, model: str, thinking: bool
) -> tuple[LLMRequest, LLMResponse, int]:
    """One call, retried with backoff when the model server is unreachable."""
    request = build_request(case.changes, case.set_context(), model=model, thinking=thinking)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        response = client.complete(request)
        unreachable = response.stop_reason is None and response.error is not None
        if not unreachable or attempt == MAX_ATTEMPTS:
            return request, response, attempt
        time.sleep(2**attempt)
    raise AssertionError("unreachable")  # pragma: no cover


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
            if response.input_tokens == 0:
                msg = f"{case.id}: response without token counts; not scoring"
                raise RuntimeError(msg)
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
                    "usage": {
                        "input_tokens": response.input_tokens,
                        "output_tokens": response.output_tokens,
                    },
                    "in_tokens": response.input_tokens,
                    "out_tokens": response.output_tokens,
                    "latency_s": round(response.latency_ms / 1000, 2),
                },
            )
            print(
                f"{case.id} rep{rep}: grounded={scores['grounded']:.0f} "
                f"{response.latency_ms / 1000:.1f}s"
            )
    state = out_dir.parent / "_state.json"
    state.write_text(
        json.dumps({"metrics": METRICS, "perf_fields": PERF_FIELDS}, indent=2) + "\n", "utf-8"
    )
    return results


def summarize(results: Path) -> str:
    errors = results.with_name("errors.jsonl")
    if not results.exists():
        count = len(errors.read_text("utf-8").splitlines()) if errors.exists() else 0
        return f"No scored rows. {count} call(s) failed; see {errors}"
    rows = [json.loads(line) for line in results.read_text("utf-8").splitlines() if line.strip()]
    scored = [row for row in rows if row["status"] == "ok"]
    lines = [f"{len(scored)} scored rows ({len(rows) - len(scored)} truncated)"]
    for metric in METRICS:
        values = [row["grade"][metric["id"]] for row in scored if metric["id"] in row["grade"]]
        if values:
            spread = f" sd {statistics.stdev(values):.2f}" if len(values) > 1 else ""
            lines.append(
                f"  {metric['id']:<10} {statistics.mean(values):.2f}{spread} (n={len(values)})"
            )
    latency = [row["latency_s"] for row in rows]
    if latency:
        lines.append(f"  latency median {statistics.median(latency):.1f}s, max {max(latency):.1f}s")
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
    parser.add_argument("--variant", default="baseline")
    args = parser.parse_args()

    settings = Settings()
    model = args.model or settings.llm_model
    # Only diffs the app would send to the model; the rest get grouped sentences from code.
    cases = [
        case
        for case in load_cases(args.cases.split(","))
        if MIN_CHANGES_FOR_LLM <= len(case.changes) <= MAX_CHANGES_FOR_LLM
    ][: args.limit]
    out_dir = FLOW_DIR / args.variant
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
