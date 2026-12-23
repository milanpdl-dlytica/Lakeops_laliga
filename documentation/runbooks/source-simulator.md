# Runbook: source simulator

All commands run from the repository root (they read `.env` from the current directory).

| Task | Command |
|---|---|
| Check state | `uv run laliga-sim status` |
| Weekly run (one matchweek) | `uv run laliga-sim simulate-week` |
| Catch up several weeks | `uv run laliga-sim simulate-week --weeks 4` |
| Schema evolution scenario | `uv run laliga-sim apply-evolution` |
| Upgrade schema | `uv run laliga-sim migrate` |
| JSON logs (for Airflow later) | `uv run laliga-sim --log-json simulate-week` |
| Start over (DESTRUCTIVE) | `uv run laliga-sim reset --yes` then `migrate` and `seed` |

## Failure behaviour
- Every week is one transaction: on any error nothing is written, and rerunning is safe.
- Two concurrent runs serialise on an advisory lock; the second simulates the *next* week.
- `MigrationChecksumError`: someone edited an applied `V###` file. Revert the edit and add
  a new migration instead.
- `SeasonCompleteError`: all 38 matchweeks are done; `reset` to start a new season.

## Tuning
All knobs are `SIM_*` environment variables, documented in `.env.example`.
Changing `SIM_SEED` after seeding makes future weeks differ from a fresh reproduction,
so change it only together with `reset`.
