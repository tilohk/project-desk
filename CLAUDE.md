# CLAUDE.md

Project desk (working title): a local-first platform that tracks Ableton Live projects, summarizes what changed, and reports technical mix issues. It is also a portfolio case study in professional AI integration. The full plan is in `docs/PLAN.md`; read the section for the feature you are working on before changing code.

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

Before saying a change is done, run format, lint, mypy and tests. All four must pass.

## Layout

- `src/project_desk/` — the application package (`app.py` FastAPI factory, `config.py` settings, `cli.py` entry point)
- `tests/` — pytest tests, mirroring the package
- `docs/PLAN.md` — the plan and phases
- `docs/adr/` — architecture decision records
- `docs/threat-model.md` — threats and mitigations; update it when a feature adds an input, output or integration
- `docs/ai-dev-log.md` — where AI-assisted development helped or went wrong

## Rules

- **Code where possible, AI where needed.** Anything that can be measured or parsed is done in code. An LLM only turns facts that code produced into text.
- **Every LLM feature** has an output schema, a grounding check in code, a fallback without the LLM, and an eval set. No LLM feature is done without all four.
- **No creative suggestions.** Reports describe measurements and differences from references only.
- **Untrusted input:** `.als` files, track and clip names, notes, and files in the recording inbox are untrusted. Parse with size limits and `defusedxml`; never put them in a prompt without clear separation as data.
- **Local only:** the server binds to loopback addresses (enforced in `config.py`). Audio never leaves the machine.
- **Never commit** audio, `.als` files, real project data or secrets. `.gitignore` and the gitleaks hook enforce this.
- **New dependencies:** only add a package after checking it is the real, maintained project (name, publisher, repository). Never add one because a warning or error message suggested its name.
- **Decisions:** a change that affects architecture, security or a public contract gets an ADR in `docs/adr/` (copy `0000-template.md`).
- Typing is `mypy --strict`. Imports are absolute. Prefer small, pure functions that are easy to test.
