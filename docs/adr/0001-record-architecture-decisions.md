# 0001. Record architecture decisions

- **Status:** accepted
- **Date:** 2026-12-01

## Context

This project is also a portfolio case study. The reasoning behind decisions is as important as the code, and it is easy to forget why something was done once the project grows.

## Decision

Decisions that affect architecture, security, AI behavior or a contract between components are written down as short ADRs in `docs/adr/`, using `0000-template.md`. An ADR is written before or together with the change, not afterwards.

## Alternatives considered

| Option | Why not |
|---|---|
| Notes only in commit messages | Hard to find later, and they don't explain alternatives |
| One long design document | Gets out of date; individual decisions are hard to reference |

## Consequences

A small amount of writing per decision. The ADRs become a direct source for the case study.
