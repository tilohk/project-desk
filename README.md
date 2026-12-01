# Project desk (working title)

A local-first platform that keeps track of my Ableton Live projects: what changed between saves, what to do next, how projects are grouped into releases, and what technical problems the mix has. AI is used only where code can't do the job, and every AI output is checked against facts.

It is also a case study in integrating AI into real workflows with a focus on security, quality measurement and AI-assisted development. See [the plan](docs/PLAN.md), the [decision records](docs/adr/) and the [threat model](docs/threat-model.md).

**Status:** phase 0 (foundation).

## Development

Requires [uv](https://docs.astral.sh/uv/). uv installs the right Python version.

```bash
uv sync
```

```bash
uv run pre-commit install
```

```bash
uv run project-desk
```

The API runs on http://127.0.0.1:8765 (health check: `/health`, API docs: `/docs`). See [CLAUDE.md](CLAUDE.md) for all development commands.
