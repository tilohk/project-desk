# AI-assisted development log

A running record of how AI tools were used to build this project: where they helped, where they produced wrong or insecure results, and how that was caught. This becomes a section of the case study.

| Date | Phase | What happened | How it was caught | Outcome |
|---|---|---|---|---|
| 2026-12-01 | 0 | `starlette.testclient` raised a deprecation warning telling the user to install a differently named package. The agent tried to swap the dependency to that name directly. | The command was blocked by the agent's permission checks: a package name taken from tool output must be verified first (typosquatting risk). | Kept the known package and filtered that one warning in the pytest config. Added a rule to `CLAUDE.md`: never add a dependency because a message suggested its name. The successor package can be adopted after checking it. |
| 2026-12-01 | 0 | `uv init` copied the git email address into `pyproject.toml`. | Review before the first commit. | Removed; the repo will be public. |
