"""Run the change-summary eval.

Writes ``.claude/hillclimb/change_summaries/<variant>/`` in the layout the eval report expects:
``results.jsonl`` (one row per case and rep, written as each finishes), ``traces/`` (the full
exchange), and ``errors.jsonl`` (calls that never produced scorable output). Re-running resumes:
finished (case, rep) pairs are skipped.

Paid calls need ``--confirm``; without it the run plan is printed and nothing is sent.

    uv run python -m evals.change_summaries.run --cases synthetic --reps 1 --limit 5
    uv run python -m evals.change_summaries.run --cases synthetic,local --reps 2 --confirm
"""

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any, Literal

from evals.change_summaries.cases import Case, load_cases
from evals.change_summaries.grade import METRICS, grade
from project_desk.changes.llm_summary import PROMPT_VERSION, build_request
from project_desk.config import Settings
from project_desk.llm.client import AnthropicClient, LLMClient, LLMResponse
from project_desk.llm.pricing import cost_usd

FLOW_DIR = Path(".claude/hillclimb/change_summaries")
PERF_FIELDS = [
    {"id": "cost_usd", "label": "cost", "unit": "$"},
    {"id": "in_tokens", "label": "in tok"},
    {"id": "out_tokens", "label": "out tok"},
    {"id": "latency_s", "label": "latency", "unit": "s"},
]
MAX_ATTEMPTS = 3

Effort = Literal["low", "medium", "high"]


def _done(path: Path) -> set[tuple[str, int]]:
    if not path.exists():
        return set()
    rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    return {(row["case_id"], row["rep"]) for row in rows}


def _append(path: Path, row: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


def _call(
    client: LLMClient, case: Case, model: str, effort: Effort
) -> tuple[Any, LLMResponse, int]:
    request = build_request(case.changes, case.set_context(), model=model, effort=effort)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        response = client.complete(request)
        retryable = response.error is not None and any(
            kind in response.error
            for kind in ("RateLimit", "Overloaded", "InternalServer", "Connection", "Timeout")
        )
        if not retryable or attempt == MAX_ATTEMPTS:
            return request, response, attempt
        time.sleep(2**attempt)
    raise AssertionError("unreachable")  # pragma: no cover


def run_eval(
    cases: list[Case],
    client: LLMClient,
    *,
    out_dir: Path,
    model: str,
    effort: Effort = "low",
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
            request, response, attempts = _call(client, case, model, effort)
            if (
                response.error is not None
                and response.data is None
                and response.stop_reason is None
            ):
                _append(
                    errors,
                    {
                        "case_id": case.id,
                        "rep": rep,
                        "class": "api_error",
                        "error": response.error,
                        "attempts": attempts,
                    },
                )
                continue
            scores, failures = grade(case, response)
            cost = cost_usd(
                response.model,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                cache_read_tokens=response.cache_read_tokens,
                cache_write_tokens=response.cache_write_tokens,
            )
            if cost is None or response.input_tokens == 0:
                msg = f"{case.id}: missing usage or price for {response.model}; not scoring"
                raise RuntimeError(msg)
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
                    "served_model": response.model,
                    "prompt_version": PROMPT_VERSION,
                    "stop_reason": response.stop_reason,
                    "refused": response.stop_reason == "refusal",
                    "attempts": attempts,
                    "usage": {
                        "input_tokens": response.input_tokens,
                        "output_tokens": response.output_tokens,
                        "cache_read_input_tokens": response.cache_read_tokens,
                        "cache_creation_input_tokens": response.cache_write_tokens,
                    },
                    "in_tokens": response.input_tokens,
                    "out_tokens": response.output_tokens,
                    "cost_usd": cost,
                    "latency_s": round(response.latency_ms / 1000, 2),
                },
            )
            print(f"{case.id} rep{rep}: grounded={scores['grounded']:.0f} ${cost:.4f}")
    state = out_dir.parent / "_state.json"
    state.write_text(
        json.dumps({"metrics": METRICS, "perf_fields": PERF_FIELDS}, indent=2), "utf-8"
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
    cost = sum(row["cost_usd"] for row in rows)
    latency = [row["latency_s"] for row in rows]
    lines.append(f"  cost total ${cost:.4f}, per call ${cost / max(len(rows), 1):.4f}")
    if latency:
        lines.append(f"  latency median {statistics.median(latency):.1f}s, max {max(latency):.1f}s")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--cases", default="synthetic", help="comma list: synthetic,local")
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--limit", type=int, default=None, help="only the first N cases")
    parser.add_argument("--variant", default="baseline")
    parser.add_argument("--confirm", action="store_true", help="actually make paid API calls")
    args = parser.parse_args()

    cases = load_cases(args.cases.split(","))[: args.limit]
    out_dir = FLOW_DIR / args.variant
    pending = len(cases) * args.reps - len(_done(out_dir / "results.jsonl"))
    plan = f"{len(cases)} cases x {args.reps} reps on {args.model} (effort {args.effort})"
    print(f"{plan}: {pending} calls")
    if not args.confirm:
        print("Dry run. Add --confirm to make the calls.")
        return
    # Same credentials as the app: PROJECT_DESK_ANTHROPIC_API_KEY in .env, else the SDK's own
    # resolution (ANTHROPIC_API_KEY or an `ant auth login` profile).
    key = Settings().anthropic_api_key
    results = run_eval(
        cases,
        AnthropicClient(None if key is None else key.get_secret_value()),
        out_dir=out_dir,
        model=args.model,
        effort=args.effort,
        reps=args.reps,
    )
    print(summarize(results))


if __name__ == "__main__":
    main()
