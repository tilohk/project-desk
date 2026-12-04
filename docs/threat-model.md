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
| Local LLM (Ollama) | Local service | Runs on this machine; reached only through a loopback URL (ADR 0007) |
| LLM output | **Untrusted** | Validated and grounded before use |
| Third-party packages and CI actions | Supply chain risk | |

## Threats and mitigations

| # | Threat | Affected | Mitigation | Status |
|---|---|---|---|---|
| T1 | Exposing the API on the network | API | Loopback-only binding enforced in `config.py`, with tests | Done (phase 0) |
| T2 | Malicious `.als` (zip bomb, XML entity attacks, huge files) | Parser | Size limits checked while decompressing, `defusedxml`, unknown encodings rejected, property-based fuzz tests. The size limits bound parsing time, so no separate timeout (ADR 0005) | Done (phase 1) |
| T3 | Path traversal or symlinks out of watched folders | Watcher, inbox, checks | Paths are resolved and must lie inside a configured root; symlinks and hidden files are rejected (tests cover `..`, symlinked files and symlinked folders). The missing-sample check takes paths from the set file: it only tests whether a file exists and never opens it, and malformed paths count as missing (ADR 0009) | Done for the watcher (phase 1), checks (phase 3) and inbox (phase 5: only `take-*.json` directly in the inbox, events from subfolders ignored, symlinked audio rejected) |
| T4 | Prompt injection through names, notes or sidecar data | LLM features | Lesson from the removed change summaries (ADR 0007, 0008): prompt-only separation failed on an 8B model, masking names with placeholders in code worked by design. Recommendations were built the same way (ADR 0013): tracks as placeholders with a role derived in code, samples as placeholders, plugins only as a category; structured output, grounding check, injection cases in the eval | No feature sends text to a model since phase 7: the recommendations model was removed (ADR 0013). Recommendations show names only as React text, and the injection eval cases check code's own words |
| T5 | Trusting LLM output | UI, reports | JSON schema (structured outputs), Pydantic validation, grounding check, rendered as text by React (never as HTML), fallback without the LLM. Recommendations are written in code (ADR 0013): actions from a fixed list that may only fix the cited rules, tested for every rule | No LLM output is shown since phase 7 |
| T6 | Suppressed issues leaking into reports | Recommendations | Suppression filter in code before the report is built (and before any model call); tests check suppressed issues never appear. A rule's accepted value is taken from the server's own measurement, never from the request | Done (phase 6, ADR 0012) |
| T7 | Tampered or broken inbox files | Inbox | Strict sidecar model (unknown fields and versions rejected, no NaN, bare file names only, cross-field checks), 64 KB sidecar limit, WAV header read with bounded reads and checked against the sidecar, symlinks rejected, only `take-*.json` is read and it is written last (ADR 0010) | Done (phases 4 and 5): the inbox watcher only registers takes that pass `check_take`; non-finite samples are replaced before measuring; a failing analysis is stored as failed and does not stop the inbox |
| T8 | Leaking the API key | Config, git | `.env` git-ignored, Keychain later, gitleaks in pre-commit and CI | Done (phase 0) |
| T9 | Leaking unreleased music or private data | Repo, LLM | Audio and `.als` git-ignored; the LLM runs locally and its URL must be loopback, so no project data leaves the machine; eval cases from my library stay in a git-ignored file | Done. Recordings stay in the local inbox; the platform stores only measurements, and references keep no audio (ADR 0011) |
| T10 | Malicious or vulnerable dependency, typosquatting | Build | Locked dependencies, `pip-audit` in CI, Dependabot, actions pinned to SHAs, rule to verify new package names | Done (phase 0) |
| T11 | DNS rebinding: a malicious domain resolving to 127.0.0.1 reads the API from my browser | API | Host header must be a loopback name, otherwise 403 | Done (phase 1) |
| T14 | Drive-by requests: any open website sends writes to http://127.0.0.1:8765 (CSRF) | API | Writes with a foreign Origin are refused; write bodies must be JSON, which a plain form cannot send without a CORS preflight; the API sends no CORS headers | Done (phase 1) |
| T15 | Other local programs calling the API | API | Accepted for now: any local program can already read my files directly. A local token is added when a separate client exists; the MCP server that would have been one is deferred (ADR 0015) | Accepted |
| T16 | Malicious model weights or a compromised local model server | LLM | Ollama installed from Homebrew and models from its registry; output is untrusted anyway (schema, grounding check, rendered as text) | Accepted |
| T17 | Hostile names steering tag suggestions | Tag suggestions | Names from `.als` files are only split into lower-case words and compared with other projects' words in code; no model is involved (ADR 0014). Lengths and counts are capped so a huge set cannot slow the comparison. Suggestions are only tags I created, nothing is tagged until I accept, and the reason shows project names as React text. Only a current suggestion can be answered | Done (phase 8) |
| T12 | MCP server used to read or change data, or sending names and issues to a cloud model | MCP | Not built (ADR 0015): MCP clients run a cloud model, against ADR 0007, and untrusted names would reach an agent with tools. If revisited: names masked by default, read-only tools, local token (T15) | Not applicable |
| T13 | Unbounded LLM cost or load | LLM features | No cloud LLM, so no cost (ADR 0007). No feature calls the local model since phase 7 (ADR 0013); a future one must run only on request | Phase 7 |
