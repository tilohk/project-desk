# Project plan: Ableton project desk (working title)

A local-first platform that keeps track of my Ableton Live projects: what changed, what to do next, how they're grouped into releases, and what technical problems the mix has. AI is used only where it adds something that regular code can't, and never for creative decisions.

The project has two goals:

1. **A tool I actually use** in my music production workflow.
2. **A portfolio case study** that shows professional AI integration: security, quality measurement (evals), observability and a deliberate AI-assisted development process.

---

## 1. Guiding principles

| Principle | What it means in practice |
|---|---|
| **Code where possible, AI where needed** | BPM, sizes, clipping, loudness and frequency balance are measured in code. The LLM only turns measured facts into readable text. |
| **The model only gets facts** | Every LLM input is built from parsed or measured data. Every claim in the output must point back to a fact, and this is checked automatically. |
| **The human decides** | AI suggests tags and explains problems. I confirm, correct, or mark something as an artistic choice. |
| **No AI in creative decisions** | Reports describe technical measurements and differences from my own references. Recommendations may only propose technical fixes for a measured issue, toward its threshold, never "this would sound better if…" (ADR 0012, 0013). |
| **Local-first and private** | Unreleased music, audio and project data never leave the machine; the LLM runs locally too (ADR 0007). |
| **Measured, not assumed** | Every AI feature has a test set and a score before it counts as done. |

## 2. Scope

**In scope:**
- Automatic registration of Ableton projects with metadata
- Summaries of what changed between saves
- Notes, tags, and grouping into EPs and albums
- Technical project checks (from the `.als` file)
- Audio recording in audio_monitor and audio analysis on the platform
- Recommendations with an "artistic choice" option
- Tag suggestions from my own tagging history
- ~~An MCP server~~: deferred, see ADR 0015

**Out of scope (for now):**
- Multiple users, collaborators, hosting in the cloud
- Per-track analysis (only the stereo master is recorded)
- Automatic export or render from Ableton
- Any creative or arrangement suggestions
- A release planning agent (possible stretch goal after the case study)

## 3. Architecture

```
┌──────────────────────┐        ┌────────────────────────────────────────────────┐
│ Ableton Live         │        │ Project desk (this repo, Python, local)        │
│  *.als + Backup/     │──FS───▶│  Watcher ─▶ .als parser ─▶ Version store       │
└──────────┬───────────┘ events │                 │              │               │
           │ process tap        │                 ▼              ▼               │
┌──────────▼───────────┐        │           Project checks   Change diff         │
│ audio_monitor (Swift)│        │                 │              │               │
│  manual Record button│        │  Inbox ─▶ Audio analysis ─▶ Issues ─┐          │
│  WAV + JSON sidecar  │──FS───▶│  watcher   (DSP, Python)            │          │
└──────────────────────┘ inbox  │                                     ▼          │
                                │  Suppression rules ("artistic choice") filter  │
                                │                                     │          │
                                │  LLM layer (local Ollama): reports,            │
                                │  tag suggestions — grounded + checked          │
                                │                                     │          │
                                │  SQLite ◀─ API (FastAPI) ─▶ Web UI             │
                                └────────────────────────────────────────────────┘
```

**Components:**

| Component | Responsibility |
|---|---|
| **Project watcher** | Watches the configured Ableton folders for saved `.als` files (FSEvents via `watchdog`). Debounces Ableton's save behavior. |
| **`.als` parser** | Safely decompresses and parses the XML. Extracts tempo, time signature, tracks, devices and plugins, samples, arrangement length, and file sizes. |
| **Version store** | Saves a snapshot of the parsed project on every save (plus imported `Backup/` files), so changes can be compared over time. Stores parsed data, not copies of the `.als`. |
| **Change diff** | A structural comparison between two snapshots (tracks, devices, clips, tempo, etc.). |
| **Project checks** | Rules that run on the parsed project, like a linter. |
| **Inbox watcher** | Picks up recordings from audio_monitor and assigns them to a project. |
| **Audio analysis** | Signal processing on recordings: clipping, loudness, frequency balance, stereo and phase. Produces structured issues. |
| **Suppression rules** | Removes issues marked as artistic choices before anything is reported. |
| **LLM layer** | One small module per AI feature, each with its own prompt, output schema, test set and checks. |
| **API + web UI** | Projects, versions, notes, tags, releases, reports. |
| ~~**MCP server**~~ | Deferred (ADR 0015): MCP clients run a cloud model, so it would send project data off the machine. |

## 4. Tech stack (recommended defaults, confirm before phase 0)

| Area | Choice | Reason |
|---|---|---|
| Platform language | Python 3.13 with `uv` | Best ecosystem for audio analysis and LLM tooling |
| API | FastAPI + Pydantic | Typed schemas shared with LLM output validation |
| Database | SQLite (SQLAlchemy + Alembic migrations) | Local, single user, zero setup. Can move to Postgres later. |
| Audio analysis | `numpy`, `scipy`, `soundfile`, `pyloudnorm`, `librosa` | Standard, well-tested |
| XML parsing | `defusedxml` with size limits | Safe parsing of untrusted files |
| LLM | Local models in Ollama (ADR 0007); model chosen by eval results | Free, private, structured output via JSON schema |
| Web UI | React + TypeScript (Vite) | Common in job postings; kept simple |
| Observability | Langfuse (self-hosted) or OpenTelemetry | Traces, cost, latency per LLM call |
| Quality | `ruff`, `mypy --strict`, `pytest`, pre-commit, GitHub Actions | |
| Recording | Swift, in the existing audio_monitor repo | Already captures Ableton's audio directly |

## 5. Data model (first draft)

- **Project**: id, name, path to `.als`, folder, created, last saved, status (idea / in progress / mixing / done), current version
- **ProjectVersion**: id, project, saved at, source (save / backup import), parsed snapshot (JSON), metadata (BPM, time signature, length, track count, size), change summary
- **Note**: id, project, text, created, done flag, optional link to a version
- **Tag**: id, name, category (genre, mood, status, custom); **ProjectTag** with source (manual / AI suggestion accepted)
- **Release**: id, title, type (single / EP / album), planned date; **ReleaseTrack** with order
- **Recording**: id, project, version (at record time), file path, start, duration, sample rate, sidecar data, analysis status
- **Issue**: id, recording or version, type, frequency band, time range, measured value, threshold, severity, fingerprint, status (open / suppressed)
- **SuppressionRule**: id, project, issue type, scope, band, accepted measured value, tolerance, reason, created
- **ReferenceTrack**: id, name, genre, measured profile (loudness, frequency balance), used for comparisons
- **LLMRun**: id, feature, model, prompt version, input hash, output, check result, tokens, cost, latency

## 6. Feature design

### 6.1 Project registration

- Watch one or more root folders. A project is registered when its `.als` file is first seen.
- On each save: parse, store a new version, update the metadata, and trigger the change summary and project checks.
- Ableton writes files in several steps. Debounce (e.g. 2 s with no further changes) and ignore temporary files.
- Moved or renamed projects: match by folder identity and content, and let me merge duplicates manually in the UI.

### 6.2 Change summaries

1. Compare the new snapshot with the previous one in code. Result: a structured list of changes (`track_added`, `device_added`, `tempo_changed`, `clip_removed`, …).
2. Code writes one sentence per kind of change, with every name and number and totals computed in code ("Arrangement clips on 3 tracks, 4 removed: ...").
3. ~~LLM summaries on top~~: built, measured and removed. The grouped sentences already summarize the diff, and a local model miscounted on long diffs (ADR 0007, 0008).

### 6.3 Notes, tags, releases

- Normal create, edit, delete. Notes can be linked to a version ("noted at v14").
- Tag suggestions (phase 8, ADR 0014) come from the tags on the most similar projects, in code: features read from the set (tempo, track roles, devices, words in names, sample folders), weighted with TF-IDF, and a tag is suggested when it is clearly more common among the 10 nearest tagged projects than overall. Only my own tags are suggested, each with the projects it came from. They are shown as suggestions only; accepting or rejecting one is stored and becomes test data. A rejected tag is not suggested for that project again.

### 6.4 Project checks (from the `.als` file)

Each rule is a small function with an ID, a severity and its own unit test (ADR 0009). Rules in phase 3:
- Missing samples (error)
- Main fader above 0 dB; no limiter, clipper or maximizer on the main track (only for projects in mixing or done)
- Track fader above +1 dB; track nearly silent (below −40 dB with clips); tracks switched off; tracks without clips (info)
- Not possible from the file: sample rate mismatch (an audio device setting; phase 5) and unfrozen heavy plugins (CPU load is not stored)

Checks create the same **Issue** objects as audio analysis, so they share the same suppression rules and report.

### 6.5 Recording in audio_monitor (Swift)

- A **Record analysis take** item in the menu and context menu, plus a hotkey (⌃⌥⌘R). A visible recording indicator in the bar.
- Built in phase 4; the details and the final contract are in ADR 0010.
- The code that receives Ableton's audio (the IO proc) copies samples into a second lock-free ring buffer. No file access, allocation or locks on that thread.
- A writer thread writes a 32-bit float WAV at the tap's sample rate. On stop, it finishes the file and writes the sidecar JSON.
- Files go to the configured inbox, first as `.partial`, then renamed when complete, so the platform never reads a half-written file.
- If the ring buffer overflows, count the dropped frames and record them in the sidecar instead of failing silently.
- Extend `--selftest`: record a test signal, read it back, compare samples.

**Sidecar JSON (contract v1):**

```json
{
  "schema_version": 1,
  "take_id": "uuid",
  "source": "ableton",
  "started_at": "2026-12-01T14:32:10Z",
  "duration_s": 212.4,
  "sample_rate": 48000,
  "channels": 2,
  "format": "wav-f32",
  "audio_file": "take-2026-12-01T143210Z.wav",
  "frames": 10195200,
  "dropped_frames": 0,
  "live_metrics": {
    "integrated_lufs": -9.8,
    "max_sample_peak_db": 0.4,
    "clip_events": [{ "t_s": 92.1, "peak_db": 0.4 }]
  },
  "app_version": "1.x"
}
```

The JSON format has a schema file in this repo (`schemas/take-sidecar.v1.json`, generated from the Pydantic model). The platform rejects any other `schema_version`, unknown fields and file names with paths. `frames` lets the platform check the WAV header against the sidecar without reading audio (`project-desk-check-take`). `live_metrics` is only for display: the official numbers come from the platform's own analysis.

### 6.6 Matching recordings to projects

- The recording is assigned to the project whose `.als` was saved most recently before the recording started, and to that version (built on versions, so a save after the take doesn't hide the match; window 3 hours, configurable; ADR 0011).
- The UI shows the assignment and lets me change it, so a wrong guess is easy to fix.
- If no project was saved in the last few hours, the recording is marked "unassigned" and nothing is guessed.

### 6.7 Audio analysis

The analysis produces **Issues**, not text. First set:

| Issue type | Measurement |
|---|---|
| `clipping` | Samples at or above 0 dBFS, counted per time range, and true peak (with oversampling) |
| `loudness` | Integrated, short-term max, loudness range compared to a target I choose |
| `low_mid_buildup` (muddiness) | Energy in about 200–500 Hz compared to my references for the genre |
| `harshness` | Energy in about 2–5 kHz compared to references |
| `low_end_stereo` | Stereo width and correlation below about 150 Hz |
| `phase` | Phase correlation near or below 0 over time ranges |

- Thresholds live in a config file (`analysis/thresholds.toml`) and are part of the test set, not hard-coded in prompts. Also `true_peak` as its own rule, so clipped samples and intersample peaks are reported separately.
- Measurements are stored once per take; issues are computed on read, so new thresholds or references need no re-analysis (ADR 0011).
- Comparing to references: I record a reference track through audio_monitor and mark the take as a reference for a genre; the platform stores only its measurements. Band rules stay silent without references for the project's genre tags.
- Trends: the project page lists its takes with loudness, true peak, clipped samples and issue counts.

### 6.8 Recommendations and "artistic choice"

**Flow:** issues → suppression filter → report and UI (ADR 0012).

- In the report, each issue can be marked **"Artistic choice"** with an optional reason (e.g. "intended clipping on the drop").
- This creates a **SuppressionRule**. Suppressed issues are removed **in code, before the LLM sees anything**. The prompt never contains "please ignore X", because a prompt instruction is not reliable; a filter is.
- Suppressed issues are still measured and shown in a collapsed "Accepted as artistic choices" section, so nothing disappears silently, and I can undo the rule there.

**What a rule matches (first version):**
- The same project + issue type + frequency band (where relevant)
- **Scope**: this project only (default) or all projects (e.g. "I always clip my drums on purpose")
- **Tolerance**: the rule stores the measured value at the time I accepted it. If a later recording is clearly worse (e.g. clipping 3 dB higher, or a lot more clipped samples), the issue comes back as "worse than what you accepted". Default tolerance per issue type, adjustable.

**Known limit:** recordings start at different points, so "the clipping at 1:32" can't be reliably matched between takes. The first version therefore works per issue type and band, not per time range. Matching specific sections (e.g. by aligning takes using their loudness curves) is a possible improvement for later.

### 6.9 Report

The open issues of the latest save and the latest take in one list, most severe first, with code's messages and where each comes from. Issues that came back worse than accepted say so.

A report written by the local model was built and evaluated: it passed the checks 70% of the time with thinking mode (the gate was 90%), took 1.5 minutes, and never grouped issues or said more than the list. It was removed (ADR 0012).

### 6.10 Recommendations

Technical fixes for the open issues, written in code (ADR 0013). Each fix is an action from a fixed list (every action cuts or lowers), cites the issues it fixes, and names its targets.

- **Line:** a recommendation fixes a measured technical issue, toward its threshold. Never taste: genre, arrangement, sound design, "make it hit harder".
- **Shared causes:** problems with one cause get one fix. Example: the Main fader at +2.5 dB after the limiter is the fix for the take's clipping too.
- **Likely tracks:** only the main output is measured, so band problems are put on the tracks whose role (from the name and instruments) and devices make them the likely source. Example: low mids go to pads and keys without an EQ.
- **Eval:** 16 synthetic cases with expected fixes written by me; a test holds the code to them.

The local model was built for this with masked names, a per-request schema, grounding checks and the code fallback. It was grounded on every answer, but it named the wrong tracks and fixes more often than code (expected-fix recall 0.53 vs 0.66, no wrong fix 0.69 vs 1.00). Its only win, shared causes, became rules in code. It was removed (ADR 0013).

### 6.11 MCP server (deferred)

Planned: read-only tools such as `list_projects`, `get_project`, `get_changes(project, since)`, `get_open_issues(project)`, `search_notes(query)`.

Not built (ADR 0015). The MCP clients I use (Claude Desktop, Claude Code) run a cloud model, so every tool result (names, issues, notes) would leave the machine, against ADR 0007. Track and sample names from `.als` files are untrusted, and MCP would hand them to an agent that can run tools. For one user with the web UI the benefit is small. Revisit with names masked by default, a local token and a new ADR, if questions across projects become a real need.

## 7. Security

A threat model in `docs/threat-model.md`, based on the OWASP Top 10 for LLM applications. Main points:

| Risk | Mitigation |
|---|---|
| Malicious `.als` file (zip bomb, XML attacks) | Size limit on decompression, `defusedxml`, parsing timeouts, fuzz tests with broken files |
| Prompt injection through track names, clip names, notes, sidecar data | Treat all of these as data: clearly separated in the prompt, length limits, structured output only, grounding check. Test set includes injection attempts. |
| Model output used without checking | Every output is validated against a schema and checked against the facts. Never executed, never trusted as HTML. |
| File paths escaping the watched folders | Resolve and check all paths, ignore symlinks that point outside |
| Tampered or broken inbox files | Validate the JSON schema, check that the WAV matches the sidecar, limit file sizes |
| API access from other apps on the machine | Bind to localhost only, a local token for the API, CORS limited to the UI |
| Secrets | API key in macOS Keychain or a `.env` excluded from git; secret scanning in CI |
| Privacy of unreleased music | Audio stays local, only numbers go to the API. Recordings are converted to FLAC or deleted after analysis (configurable). |
| MCP server misuse | No MCP server (ADR 0015) |

## 8. Quality: evals and tests

| Feature | Test set | Score |
|---|---|---|
| `.als` parser | Real projects from my library (only parsed data committed), plus broken files | Exact field matches |
| Change diff | Pairs of project versions with hand-written expected changes | Exact match |
| Change sentences | All real save pairs | No crash, every change in exactly one sentence (the LLM summary eval was removed with the feature, ADR 0008) |
| Audio analysis | **Synthetic test files with known problems**: deliberately clipped audio, a +6 dB boost at 300 Hz, out-of-phase bass, etc. | Exact detection: did it find the problem, with the right value and time range |
| Suppression rules | Rule and issue combinations, including "worse than accepted" | Exact match |
| Report | Open issues after artistic choices | Exact match, suppressed issues never appear (the model-written report was evaluated and removed, ADR 0012) |
| Recommendations (model removed, ADR 0013) | Issue sets with set facts and hand-written expected fixes, injection attempts | Shared cause found, no harmful or invented action, grounding pass rate, compared with the code baseline |
| Tag suggestions | Leave-one-out on my tagged projects, and my accept / reject answers | Precision and recall against suggesting my most common tags (0.53 vs 0.39 precision on 45 projects, ADR 0014); precision of my answers |

- Evals run in CI for every change to prompts, models or thresholds. Results are stored, so the case study can show how scores changed over time.
- Model changes are decided by eval results and cost, not by feel.

## 9. Observability

- Every LLM call is traced: feature, model, prompt version, tokens, cost, latency, check result.
- A small dashboard or log view: cost per feature per week, failure rates, how often a fallback was used.
- A cost limit per day, with a fallback to template output when the limit is reached.

## 10. AI-assisted development process

- `CLAUDE.md` with architecture, conventions and commands; kept up to date.
- Write a short spec or decision record **before** each feature (`docs/adr/`), then implement with Claude Code.
- Custom skills or hooks for repeated tasks (e.g. "add a new project check rule" with tests).
- AI code review in CI, with me doing the final review.
- A running log in `docs/ai-dev-log.md`: where AI helped, where it produced wrong or insecure code, and how I caught it. This becomes a section of the case study.

## 11. Phases

Each phase ends with something working and a short write-up.

| Phase | Content | Done when |
|---|---|---|
| **0. Foundation** ✅ | Repo, `uv`, lint, type checks, tests, pre-commit, CI, `CLAUDE.md`, decision record template, first threat model draft | CI is green on an empty app; first decision records written |
| **1. Project registry** ✅ | Watcher, safe `.als` parser, version store, database, API, minimal UI; notes, tags, releases | My real Ableton folder shows up correctly with metadata; parser fuzz tests pass (done: 77 sets, 504 versions, 0 failures) |
| **2. Change summaries** ✅ | Structural diff, grouped sentences in code. LLM summaries were built and evaluated, then removed (ADR 0008) | Every version shows what changed; eval decided the LLM's role |
| **3. Project checks** ✅ | Rule engine and first rules, shared Issue model | Each rule tested; issues visible in the UI |
| **4. Recording (audio_monitor)** ✅ | Record button, writer thread, WAV + sidecar, self-test, schema in this repo | A take of a real session arrives in the inbox with valid JSON; no audio dropouts at normal load (done: a 43.6 s take of a Live session passed `project-desk-check-take` with 0 dropped frames) |
| **5. Audio analysis** ✅ | Inbox watcher, matching to projects, analysis, synthetic test files, references, trends | All synthetic problems detected correctly (done: EBU loudness cases, true peak, clipping, +6 dB band boosts, out-of-phase and wide bass, phase inversion with its time range; a real take was registered and measured) |
| **6. Artistic choices and report** ✅ | Suppression rules ("artistic choice") with "worse than accepted", the report on open issues, UI. A model-written report was built and evaluated, then removed (ADR 0012) | Suppressed issues never appear in reports; "worse than accepted" works; eval decided the LLM's role |
| **7. Recommendations** ✅ | Set facts (roles, device categories, faders), fixes from a fixed action list with shared causes and likely tracks, eval with my expected fixes. Model recommendations were built and evaluated, then removed (ADR 0013) | The model beats code in the eval, or it is removed (done: it didn't, and its one win went into code) |
| **8. Tag suggestions** ✅ | Suggestions from similar projects in code, accept / reject stored, eval on my tags (ADR 0014) | Precision and recall measured (done: on 45 tagged projects, 0.53 precision and 0.27 recall at 2 suggestions per project, vs 0.39 and 0.29 for my 3 most common tags) |
| **9. MCP server** (deferred) | Read-only tools, documentation | Deferred (ADR 0015): it would send project data to a cloud model and untrusted names to an agent with tools, for little benefit to one user |
| **10. Case study** ✅ | Write-up with eval results on my portfolio, a cover from a synthetic demo library, cleaned-up README. The demo video and a separate architecture diagram were dropped | Published in the portfolio ([project desk](https://www.tilohk.dev/projects/project-desk), from tilohk/portfolio#25) |

Phase 4 is in a different repo and doesn't depend on phases 1–3, so it can be done in parallel.

## 12. Risks

| Risk | Mitigation |
|---|---|
| The `.als` format changes between Ableton versions or is harder to parse than expected | Start the parser with my real projects; test across several Live versions; keep unknown parts as raw data |
| Scope grows into a full project management tool | Keep the normal create/edit features minimal; the time goes into the AI and quality parts |
| Recording disturbs audio_monitor's real-time behavior | Separate ring buffer and writer thread; measure dropped frames; self-test |
| Audio analysis thresholds are noisy and produce too many false warnings | Tune with references and synthetic tests; suppression rules; severity levels |
| LLM costs | Local model only, no cloud cost (ADR 0007) |

## 13. Decisions made

- Recording is **manual** (a Record button in audio_monitor).
- Recordings are matched to the **most recently saved project**, and can be reassigned in the UI.
- Issues can be marked as **"artistic choice"** and are then filtered out in code before reporting; they come back only if they get clearly worse.
- No MCP server for now: it would send project data to a cloud model (ADR 0015).
- Tag suggestions are written in code, from my own tags on similar projects; no model was built for them (ADR 0014).
- The report on open issues is written in code; the model's job is technical recommendations, not restating issues (ADR 0012).
- Recommendations are written in code as well: the local model didn't beat rules on roles and devices (ADR 0013).
- The platform is **local-only and single-user** for now.

## 14. Open decisions

- Confirm the tech stack in section 4 (especially React + TypeScript for the UI).
- Repository name and whether it's public from the start (recommended: public, with no real audio or private project data committed).
- Langfuse (self-hosted) or plain OpenTelemetry for tracing.
- Recordings after analysis: keep as FLAC, or delete.
