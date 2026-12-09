# ADR-0011 — Python runtime and dependency management

- **Status:** Accepted (2026-12-09)
- **Date:** 2026-12-09
- **Related:** Master plan §7.1, §21.2; engineering rules

## Context

The current machine has Python 3.13.9 (Anaconda) on `PATH`, a `py` launcher with only 3.14.6, and
unpinned global packages including FastAPI, SQLAlchemy and pytest. `uv` and `poetry` are not
installed. The plan requires pinned, reproducible dependencies.

Using the global Anaconda environment would make builds non-reproducible and risk version
conflicts.

## Decision

- Target **Python 3.13** for the API/worker (mature wheel support for PyMuPDF, asyncpg,
  Playwright tooling, and the chosen web framework).
- Create a dedicated project environment; never run the app from the Anaconda base environment.
- Manage dependencies with **`uv`** (`pyproject.toml` + `uv.lock`) if installation is approved;
  otherwise use `python -m venv` + `pip-tools` with hashed `requirements.txt`.
- Pin direct and transitive dependencies; CI installs from the lockfile only.
- Separate dev/test groups: `ruff`, `mypy`, `pytest`, `pytest-asyncio`, `httpx`, `pip-audit`.
- Runtime image uses the same Python minor version as development.

## Alternatives considered

1. **Poetry** — capable, but not installed and slower; no decisive advantage here.
2. **Plain `requirements.txt` without a lock** — simple but violates reproducibility.
3. **Use Anaconda base** — rejected: unpinned global state, hard to reproduce in Docker.

## Consequences

- A first-time setup step installs `uv` (or pip-tools) — a tooling change requiring approval.
- Docker images install from the lockfile; no `pip install` of unpinned ranges.
- Python 3.14 is avoided until all pinned dependencies ship compatible wheels.

## Open questions

- Approve `uv` installation or prefer pip-tools (recommended: `uv`).
- Whether to add `pre-commit` hooks in Phase 1 (recommended: yes, lint/format only).
