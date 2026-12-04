# 0002. Local-first, single user

- **Status:** accepted
- **Date:** 2026-12-01

## Context

The platform handles unreleased music: project files, recordings and notes. It is used by one person on one Mac. Hosting it would add authentication, encryption and operating costs without a current need.

## Decision

- The platform runs locally and the API binds only to loopback addresses. This is enforced in `config.py`, not only documented.
- Audio and `.als` files never leave the machine. Only derived data (metadata, structural differences, measured numbers) is given to the LLM, which runs locally (ADR 0007).
- There is a single user. A local API token for other local clients (the watcher, the MCP server) is added when those clients exist. The MCP server is deferred (ADR 0015).

## Alternatives considered

| Option | Why not |
|---|---|
| Hosted web app | Needs real authentication and storage of private audio in the cloud; no current need |
| Local LLM only | Weaker quality for summaries; kept as a possible fallback, decided per feature by evals |

## Consequences

Simpler security model. Collaboration features are out of scope until this ADR is replaced. Sending derived data to the LLM API is still a privacy decision and is documented per feature in the threat model.
