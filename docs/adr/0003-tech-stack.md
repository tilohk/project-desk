# 0003. Tech stack and tooling

- **Status:** accepted
- **Date:** 2026-12-01

## Context

The platform needs audio analysis, XML parsing, LLM integration and a small web UI. Recording lives in the existing Swift app audio_monitor.

## Decision

- **Python 3.13 with uv** for the platform: dependencies are locked in `uv.lock` and CI installs with `--locked`.
- **FastAPI + Pydantic** for the API and for validating LLM output against schemas.
- **SQLite** with SQLAlchemy and Alembic (from phase 1).
- **React + TypeScript (Vite)** for the web UI (from phase 1).
- **Quality gates:** ruff (format and lint, including the bandit security rules), mypy in strict mode, pytest with at least 90 % branch coverage, pre-commit hooks, and CI on GitHub Actions.
- **Supply chain:** CI actions are pinned to commit SHAs, Dependabot updates them weekly, `pip-audit` checks locked dependencies, and gitleaks scans for secrets.

## Alternatives considered

| Option | Why not |
|---|---|
| TypeScript for everything | Audio analysis and LLM eval tooling are much stronger in Python |
| Poetry / pip-tools | uv is faster and manages the Python version as well |
| Postgres from the start | Unneeded for a local single-user app; SQLAlchemy keeps the move open |

## Consequences

Two languages in the platform (Python, TypeScript) plus Swift in audio_monitor. Strict typing and coverage slow down early prototyping slightly but keep AI-generated code honest.
