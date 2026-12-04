# Project desk (working title)

A local-first platform that keeps track of my Ableton Live projects: what changed between saves, what to do next, how projects are grouped into releases, and what technical problems the mix has. AI is used only where code can't do the job, and every AI output is checked against facts.

It is also a case study in integrating AI into real workflows with a focus on security, quality measurement and AI-assisted development. See [the plan](docs/PLAN.md), the [decision records](docs/adr/) and the [threat model](docs/threat-model.md).

**Status:** phase 9 (MCP server) is deferred: MCP clients run a cloud model, so it would send project data off the machine and untrusted names to an agent with tools, for little benefit to one user ([ADR 0015](docs/adr/0015-no-mcp-server-for-now.md)). Next is the case study. Phase 8 (tag suggestions): each project is suggested the tags of the projects most like it, read from the set: tempo, track roles, devices, words in names and sample folders. Code only: on my 45 tagged projects it is right on 53% of its suggestions, against 39% for my most common tags. Suggestions come with the projects they came from, and accepting or rejecting them is stored for the next eval ([ADR 0014](docs/adr/0014-tag-suggestions.md)). Phase 7 (recommendations): every open problem gets a technical fix from a fixed list of actions that only cut or lower. Problems with one cause get one fix (the Main fader above 0 dB after the limiter is also the fix for the take's clipping), and band problems are put on the tracks whose role and devices make them the likely source. The local model was built for this with masked names and grounding checks; it passed every check but picked wrong fixes more often than code, so it was removed and its one win became rules in code ([ADR 0013](docs/adr/0013-recommendations.md)). Phase 6 (artistic choices and report): any issue can be marked as an artistic choice, for this project or all projects; it disappears from the checks, takes and report, and comes back only when a later take is clearly worse than the value I accepted. The project page lists the open issues of the latest save and the latest take, most severe first. A report written by the local model was built and evaluated, and removed because it didn't beat that list; the model's next job is technical recommendations ([ADR 0012](docs/adr/0012-artistic-choices-and-report.md)). Phase 5 (audio analysis): takes from audio_monitor's inbox are registered, matched to the project saved just before them, and measured: loudness (BS.1770 / EBU R128), true peak, clipping with time ranges, spectral balance against my references, low end stereo and phase. Issues come from thresholds in a config file and are tested on synthetic problem files ([ADR 0011](docs/adr/0011-audio-analysis.md)). Phase 4: audio_monitor records analysis takes (32-bit float WAV plus a JSON sidecar) into an inbox folder, and `project-desk-check-take` validates them against the contract ([ADR 0010](docs/adr/0010-recording-take-contract.md)). Phase 3: every project shows technical issues found in its latest save: missing samples, gain on the main and track faders, a missing limiter once the project is in mixing, and switched-off or empty tracks ([ADR 0009](docs/adr/0009-project-checks.md)). Every version shows what changed since the previous save, as one sentence per kind of change. An AI summary of the changes was built, evaluated and removed ([ADR 0008](docs/adr/0008-drop-ai-change-summaries.md)).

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
