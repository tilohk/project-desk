# Project desk (working title)

A local-first platform that keeps track of my Ableton Live projects: what changed between saves, what to do next, how projects are grouped into releases, and what technical problems the mix has. AI is used only where code can't do the job, and every AI output is checked against facts.

It is also a case study in integrating AI into real workflows with a focus on security, quality measurement and AI-assisted development. See [the plan](docs/PLAN.md), the [decision records](docs/adr/) and the [threat model](docs/threat-model.md).

**Status:** phase 1 (project registry) — Live Sets are registered automatically with their metadata and full version history from Ableton's backups, and can be organized with notes, tags, statuses and releases.

## Running it

Requires [uv](https://docs.astral.sh/uv/) (it installs the right Python version) and Node 24 for the UI (pinned in `mise.toml`).

1. Tell it where your Live Sets are. Copy `.env.example` to `.env` and set the folders:

   ```bash
   cp .env.example .env
   ```

2. Build the web UI once:

   ```bash
   cd ui && npm ci && npm run build && cd ..
   ```

3. Start it:

   ```bash
   uv run project-desk
   ```

Open http://127.0.0.1:8765. The first start scans all sets and imports their backups (about a minute for ~80 sets with ~500 backups), then follows changes as you save in Ableton. The database lives in `~/Library/Application Support/project-desk`.

## Development

```bash
uv sync
```

```bash
uv run pre-commit install
```

API docs: http://127.0.0.1:8765/docs. See [CLAUDE.md](CLAUDE.md) for all development commands.
