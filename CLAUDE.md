# CLAUDE.md

Project desk (working title): a local-first platform that tracks Ableton Live projects, shows what changed, and reports technical mix issues. It is also a portfolio case study in professional AI integration. The full plan is in `docs/PLAN.md`; read the section for the feature you are working on before changing code.

## Commands

All tools run through `uv`; never use the system Python (3.9).

| Task | Command |
|---|---|
| Install / sync dependencies | `uv sync` |
| Run the API locally | `uv run project-desk` (binds to 127.0.0.1:8765) |
| Format | `uv run ruff format .` |
| Lint | `uv run ruff check .` |
| Type check | `uv run mypy` |
| Tests with coverage | `uv run pytest --cov` |
| All pre-commit hooks | `uv run pre-commit run --all-files` |
| Check a recorded take (sidecar + WAV header) | `uv run project-desk-check-take path/to/take-….json` |
| Parser check against my real library (local only) | `PROJECT_DESK_REAL_LIBRARY="/path/to/projects" uv run pytest tests/test_als_real_library.py` |

Evals:

| Task | Command |
|---|---|
| Grade the recommendations against my expected fixes | `uv run python -m evals.recommendations.run` |
| Case sheet to write the expected fixes from | `uv run python -m evals.recommendations.sheet > evals/recommendations/CASES.md` |
| Score tag suggestions on my tags and answers (reads the real database read-only; output stays local) | `uv run python -m evals.tags.run` |

The expected fixes in `evals/recommendations/expected.toml` are written by me, never generated, and a test holds `recommend/plan.py` to them (ADR 0013). No feature uses the local model: the removed change-summary (ADR 0008), report (ADR 0012) and recommendation (ADR 0013) model runners are in git history. Tag suggestions are code only too (ADR 0014).

Web UI (in `ui/`, Node version pinned in `mise.toml`):

| Task | Command |
|---|---|
| Install | `npm ci` |
| Dev server with hot reload (proxies `/api` to :8765) | `npm run dev` |
| Type check / lint / tests | `npm run typecheck`, `npm run lint`, `npm test` |
| Build (output is served by the backend) | `npm run build` |

Before saying a change is done, run format, lint, mypy and tests (and the UI checks when `ui/` changed). All must pass. When chaining checks in a shell, use `set -o pipefail` so a failing command piped into `tail` still stops the chain.

## Layout

- `src/project_desk/` — the application package
  - `app.py` FastAPI factory, `config.py` settings, `cli.py` entry point
  - `als/` safe `.als` parser and snapshot models
  - `db/` SQLAlchemy models, sessions, Alembic migrations
  - `importer.py` registers sets and versions; `watcher.py` follows the root folders
  - `api/` routers, schemas, queries, and `security.py` (Host/Origin checks, CSP)
  - `changes/` structural diff and grouped sentences (no LLM)
  - `checks/` rules on a set (one function and test per rule), the shared `Issue` model, and `suppression.py` (artistic choices, "worse than accepted", ADR 0012)
  - `review.py` the issues of a project or take after its artistic choices, and the report's open issues in order; used by the checks, take and report endpoints
  - `analysis/` audio measurements (streaming, numpy/scipy), `thresholds.toml`, and the audio rules that turn measurements into issues (ADR 0011)
  - `recordings.py` registers takes from the inbox, measures them and matches them to projects
  - `takes/` the sidecar contract for recordings from audio_monitor and the take check (ADR 0010)
  - `llm/` client interface (local Ollama implementation) and run logging; no feature uses it now
  - `recommend/` technical fixes written in code (ADR 0013): the action list (`actions.py`), facts with track roles and device categories (`facts.py`), the fixes with shared causes and likely tracks (`plan.py`), gathering from the database (`service.py`)
  - `tagging/` tag suggestions from similar projects (ADR 0014): set features (`features.py`), the TF-IDF neighbour vote (`suggest.py`), the library and my answers from the database (`service.py`)
- `evals/recommendations/` cases built with the real rules, my expected fixes, grading and case sheet
- `evals/tags/` leave-one-out on my tags against the most-common-tags baseline, and the precision of my answers
- `ui/` — React + TypeScript web UI (Vite)
- `tests/` — pytest tests; `tests/als_builder.py` builds synthetic Live Sets and `tests/synthetic_audio.py` synthetic problem audio (real sets and audio are never committed)
- `schemas/` — JSON Schemas generated from Pydantic models (regenerate with `uv run python -m project_desk.takes.sidecar > schemas/take-sidecar.v1.json`)
- `docs/PLAN.md` — the plan and phases
- `docs/adr/` — architecture decision records
- `docs/threat-model.md` — threats and mitigations; update it when a feature adds an input, output or integration
- `docs/ai-dev-log.md` — where AI-assisted development helped or went wrong

## Rules

- **Code where possible, AI where needed.** Anything that can be measured or parsed is done in code. An LLM only turns facts that code produced into text.
- **Every LLM feature** has an output schema, a grounding check in code, a fallback without the LLM, and an eval set. No LLM feature is done without all four. Features depend on `LLMClient`, never on the SDK directly; tests use `tests/fake_llm.py` and never call the API.
- **Changing a prompt, schema, model or grounding rule** bumps that feature's `PROMPT_VERSION` and needs an eval run before merging.
- **An LLM feature must beat code.** If an eval shows code does the job as well, remove the LLM (ADR 0008).
- **No creative suggestions.** Reports describe measurements and differences from references only. Recommendations may only propose a technical fix for a measured issue, from the fixed action list, toward its threshold; never taste, genre or arrangement (ADR 0012, 0013).
- **Untrusted input:** `.als` files, track and clip names, notes, and files in the recording inbox are untrusted. Parse with size limits and `defusedxml`; never put them in a prompt without clear separation as data. Prefer not sending them at all: replace names with placeholders and restore them in code (ADR 0007).
- **Local only:** the server binds to loopback addresses and the LLM is a local Ollama server on a loopback URL (both enforced in `config.py`). No project data, audio or text leaves the machine; there is no cloud LLM (ADR 0007).
- **Never commit** audio, `.als` files, real project data or secrets. `.gitignore` and the gitleaks hook enforce this.
- **New dependencies:** only add a package after checking it is the real, maintained project (name, publisher, repository). Never add one because a warning or error message suggested its name.
- **Decisions:** a change that affects architecture, security or a public contract gets an ADR in `docs/adr/` (copy `0000-template.md`).
- **Database changes** need a migration: `uv run alembic -c alembic.ini revision --autogenerate -m "..."`, then review it. `tests/test_db.py` fails if models and migrations differ.
- **Datetimes** are always timezone-aware UTC (ruff `DTZ` rules; the database rejects naive values).
- Typing is `mypy --strict`. Imports are absolute. Prefer small, pure functions that are easy to test.
