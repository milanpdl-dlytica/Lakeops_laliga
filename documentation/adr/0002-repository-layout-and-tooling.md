# 0002. Repository layout and tooling: one repo, uv workspace, one package per runtime

- **Status:** Accepted
- **Date:** 2026-12-23
- **Phase:** 0

## Context
The platform has components with *conflicting* runtime dependencies:

| Component | Runs in | Heavy dependencies |
|---|---|---|
| Source simulator | dev machine / a job | psycopg, Faker |
| Spark platform library | Spark driver + executors | pyspark (must equal cluster Spark version) |
| Airflow DAGs | Airflow image | apache-airflow + providers (strict pins) |
| Maintenance Copilot | its own container | FastAPI, PyIceberg, openai |

Installing all of these into one environment would couple their versions (Airflow pins
alone conflict with many libraries) and bloat every container image.

## Options considered
1. **Single package, single environment** - simplest, but couples Airflow/Spark/FastAPI
   versions and ships everything everywhere.
2. **Multiple repositories** - strong isolation, but cross-cutting changes need several PRs
   and the learning narrative is split.
3. **One repository, uv workspace, one package per runtime** - isolation of runtime
   dependencies with a single lock file, shared tooling and atomic cross-component changes.

## Decision
Option 3.

- Package manager: **uv** (fast, lock file, workspace support, manages the Python version).
- Python **3.12** for all components. The host has 3.15, which PySpark does not support;
  uv downloads 3.12 for the project. The exact Spark/PySpark pairing is fixed in the
  compatibility spike (Phase 2) and may refine this.
- Workspace members are added as phases introduce them: `simulator/` (Phase 1), then the
  platform library, the copilot service.
- Airflow is **not** a workspace member: it is installed in its own image with Airflow's
  official constraints file, and DAGs import nothing from the platform library.
- Tooling: **ruff** (lint + format, incl. bandit `S` rules), **pytest** (unit + `integration`
  marker using testcontainers), **pre-commit** (ruff, secret/`.env` guards).
- Docs live in `documentation/`; project instructions in `CLAUDE.md`; progress in
  `PROJECT_STATUS.md`.

## Consequences
- A shared `uv.lock` resolves all members together, so members must remain co-installable
  for development even though they ship separately. If that ever becomes impossible
  (e.g. copilot and pyspark disagree on a transitive pin), split that member into its own
  lock/project.
- Each runtime image installs only its own member.
