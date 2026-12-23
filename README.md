# LakehouseOps - La Liga

An end-to-end, production-style lakehouse platform built step by step as a learning project:
Supabase PostgreSQL → Spark → Apache Iceberg on RustFS (Bronze / Silver / Gold), orchestrated
by Airflow, with an Iceberg Maintenance Copilot (FastAPI + OpenAI, human-approved actions).

**Status:** Phase 1 complete (source system). See [PROJECT_STATUS.md](PROJECT_STATUS.md).
**Docs:** [documentation/](documentation/README.md)

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) and Docker (for integration tests).

```powershell
uv sync                                    # Python 3.12 venv + dependencies
copy .env.example .env                     # then set SUPABASE_DB_URL
uv run pytest -m "not integration"         # fast unit tests
uv run pytest -m integration               # full lifecycle on a throwaway Postgres 17

uv run laliga-sim migrate                  # create schema laliga
uv run laliga-sim seed                     # clubs, squads, 380 fixtures
uv run laliga-sim simulate-week            # play the next matchweek
uv run laliga-sim status
```

## Repository layout

| Path | Purpose |
|---|---|
| `simulator/` | Mock La Liga source system (schema migrations, seeding, weekly simulation) |
| `documentation/` | Architecture, phase reports, ADRs, runbooks |
| `CLAUDE.md` | Project rules for AI-assisted development |
| `PROJECT_STATUS.md` | Current phase, progress, risks |

Later phases add the Spark platform library, table configs, Airflow DAGs, infrastructure
(Docker Compose, Kubernetes) and the maintenance copilot service.
