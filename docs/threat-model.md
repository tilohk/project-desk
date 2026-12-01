# Threat model (draft)

Status: draft from phase 0. Updated whenever a feature adds an input, an output or an integration. Based on the OWASP Top 10 for LLM applications and general application security.

## System and trust boundaries

| Component | Trust level | Notes |
|---|---|---|
| Me (the single user) | Trusted | |
| Local API and web UI | Trusted code, untrusted input | Bound to loopback only (ADR 0002) |
| `.als` project files | **Untrusted** | Can come from collaborators or downloads |
| Track, clip, device and sample names inside `.als` | **Untrusted** | Free text that ends up near prompts |
| Notes I write | Mostly trusted | Still treated as data in prompts |
| Recording inbox (WAV + JSON sidecar) | **Untrusted** | Any local process can write files there |
| LLM API (Claude) | External service | Receives derived data only |
| LLM output | **Untrusted** | Validated and grounded before use |
| Third-party packages and CI actions | Supply chain risk | |

## Threats and mitigations

| # | Threat | Affected | Mitigation | Status |
|---|---|---|---|---|
| T1 | Exposing the API on the network | API | Loopback-only binding enforced in `config.py`, with tests | Done (phase 0) |
| T2 | Malicious `.als` (zip bomb, XML entity attacks, huge files) | Parser | Size limit while decompressing, `defusedxml`, parse timeout, fuzz tests | Phase 1 |
| T3 | Path traversal or symlinks out of watched folders | Watcher, inbox | Resolve paths, reject anything outside the configured roots, ignore symlinks pointing outside | Phase 1, 5 |
| T4 | Prompt injection through names, notes or sidecar data | LLM features | Data clearly separated in prompts, length limits, structured output only, grounding check, injection cases in eval sets | Phase 2, 6 |
| T5 | Trusting LLM output | UI, reports | Schema validation, grounding check, rendered as text (never as HTML), fallback on failure | Phase 2, 6 |
| T6 | Suppressed issues leaking into reports | Recommendations | Suppression filter in code before the LLM call; tests check suppressed issues never appear | Phase 6 |
| T7 | Tampered or broken inbox files | Inbox | JSON schema validation, reject unknown major versions, check WAV matches sidecar, size limits, only read files after the `.partial` rename | Phase 5 |
| T8 | Leaking the API key | Config, git | `.env` git-ignored, Keychain later, gitleaks in pre-commit and CI | Done (phase 0) |
| T9 | Leaking unreleased music or private data | Repo, LLM API | Audio and `.als` git-ignored; only derived data sent to the LLM API; recordings deleted or compressed after analysis | Partly (phase 0); rest in 5 |
| T10 | Malicious or vulnerable dependency, typosquatting | Build | Locked dependencies, `pip-audit` in CI, Dependabot, actions pinned to SHAs, rule to verify new package names | Done (phase 0) |
| T11 | Other local apps calling the API | API | Local API token, CORS limited to the UI | Phase 1 |
| T12 | MCP server used to read or change data | MCP | Read-only tools, localhost only | Phase 8 |
| T13 | Unbounded LLM cost | LLM features | Templates for small changes, daily cost limit with fallback | Phase 2 |
