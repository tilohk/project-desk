# 0015. No MCP server for now

- **Status:** accepted
- **Date:** 2026-12-04

**In short:** phase 9 was planned as a read-only MCP server for Claude Desktop and Claude Code. It is not built. Any MCP client I would use runs a cloud model, so the server would send project data off the machine (against ADR 0007). It would also put untrusted names from `.als` files in front of an agent that can run tools. And for one user who already has the web UI, it adds little. Phase 9 is deferred, not replaced.

## Context

PLAN §6.11 planned read-only tools (`list_projects`, `get_project`, `get_changes`, `get_open_issues`, `search_notes`) so that Claude could answer questions about my library. Before building it I asked what it would add at this stage, after phases 1–8:

- **What it would add:** questions across projects in plain language ("which projects in mixing have clipping in their last take?"), real data in my coding sessions on this repo, and an MCP chapter for the case study.
- **Who would read the data:** Claude Desktop and Claude Code use a cloud model. Whatever a tool returns goes into that conversation: project, track and sample names, issues, notes. ADR 0007 says no project data leaves the machine. A local MCP client running the Ollama model would keep it local, but the local model lost to code in phases 2, 6 and 7.
- **Untrusted text reaching an agent:** track and sample names come from `.als` files and are untrusted (T4). Our own features keep them away from the model by masking names (ADR 0007), or by never sending them. An MCP tool would hand them to an agent that, in Claude Code, can run shell commands. Read-only tools don't help here: the risk is what the agent does after reading, not what the server lets it write.
- **What I use:** I am the only user. The project list already filters by name, status and tag, and each project page shows its issues, changes, takes and tags.

## Decision

- No MCP server for now. Phase 9 is marked deferred in the plan, and the project goes on to the case study (phase 10).
- No other feature takes its place. A cross-project view in the UI (open issues across projects, a recent-changes feed) was considered and not chosen for now.
- The local API stays without a token (T15): there is still no second client.

## Alternatives considered

| Option | Why not |
|---|---|
| Read-only MCP server, as planned | Sends project data to a cloud model, against ADR 0007, and gives untrusted names to an agent with tools. Small benefit for one user with the web UI. |
| MCP server with names masked by default, a local token, and real names only when switched on in config | The honest version, and a good case-study chapter. Still sends my data to the cloud in aggregate, and needs an ADR that changes 0007. Not worth it while I don't use it. |
| MCP with a local client and the Ollama model | Keeps data local, but the local model lost to code three times. A chat on top of it would be its weakest use. |
| A cross-project page in the UI instead | Considered and left for later. The same questions can be answered there, in code, without a model. |

## Consequences

- ADR 0007 stays as it is: no project data leaves the machine.
- T12 (MCP misuse) does not apply, and T15 stays accepted with no second client.
- The case study gets a fourth "decided by asking what it adds" point, this time before building anything.
- **Revisit when:** I want to ask questions across projects often enough that a UI page doesn't cover them, or a local model good enough for tool use is available. Start from the masked-names version above, with a new ADR that changes 0007 on purpose.
