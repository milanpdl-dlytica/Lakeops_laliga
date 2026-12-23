# Phase 1 - Source system (Supabase `laliga` schema + weekly simulator)

- **Status:** ✅ Complete (2026-12-23)
- **Goal:** a realistic, reproducible operational source that produces exactly the data
  problems the lakehouse must solve.

## Architectural position
The simulator plays the role of "the outside world": the club/stats providers writing to an
operational database. It is **not** part of the platform; the platform only ever *reads*
`laliga.*`. That is why it is its own package and will never ship in a Spark image.

## Structure

```
simulator/
├── pyproject.toml                 # package laliga-simulator, CLI entrypoint `laliga-sim`
├── src/laliga_simulator/
│   ├── cli.py                     # typer commands; maps errors -> exit codes
│   ├── seeding.py                 # use-case: seed clubs, squads, 380 fixtures
│   ├── simulation.py              # use-case: one matchweek = one transaction
│   ├── repository.py              # ALL SQL (Repository pattern)
│   ├── match_engine.py            # pure, deterministic match simulation
│   ├── squad.py, schedule.py      # pure generators (squads, round-robin, kickoff slots)
│   ├── reference.py               # 20 clubs of 2025-26 (+ hidden 'strength')
│   ├── migrator.py                # versioned, checksummed SQL migrations
│   ├── settings.py, db.py, logging_config.py, exceptions.py
│   └── sql/
│       ├── migrations/V001__create_laliga_source_schema.sql
│       └── evolutions/E001__add_expected_goals.sql
└── tests/
    ├── unit/                      # pure logic, no DB (1,521 cases incl. 300-seed property tests)
    └── integration/               # full lifecycle on throwaway Postgres 17 (testcontainers)
```

**Dependency direction:** `cli → seeding/simulation → repository → (psycopg)`; the use-cases
also call the pure generators. Generators never import the repository, so they are testable
without a database.

## Data flow of one `simulate-week`

```
BEGIN; pg_advisory_xact_lock
  1 late stats      finished-without-stats matches  → stats rows (backdated)
  2 postponed games postponed ≥2 weeks ago          → finished + events + stats
  3 this matchweek  scheduled                       → finished/postponed, events, stats (some deferred)
  4 corrections     earlier weeks                   → stat revisions, assist reassignments
  5 duplicates      this week's stats               → resent copies
  6 players         market values                   → updated (SCD)
  7 EOD snapshots   Tue..Mon season-to-date         → 3,500 rows (+ resent copies)
COMMIT
```
A failure anywhere rolls back the whole week, so a week is never half-written.

## Data model and scenarios
See [source-data-model.md](../architecture/source-data-model.md) and
[ADR-0003](../adr/0003-source-schema-design.md).

## Verification
| Check | Result |
|---|---|
| `ruff check` / `ruff format --check` | clean |
| Unit tests | 1,521 passed |
| Integration tests (Postgres 17 container) | 9 passed: idempotent migrations, checksum tamper detection, seed-once, every scenario appears, watermark trap reproduced, scores and assists reconcile after dedup and corrections, schema evolution |
| Supabase | migrated (V001), seeded (20 teams, 500 players, 380 fixtures), matchweeks 1-3 simulated (~5 s per week) |

State of Supabase after this phase:

| Table | Rows |
|---|---|
| teams | 20 |
| players | 500 |
| matches | 380 (30 finished) |
| match_events | 445 |
| player_match_stats | 888 (incl. duplicates; one match's stats deferred to week 4) |
| player_eod | 10,701 |

## Lessons / concepts
- **Event time vs processing time.** `kickoff_at` says when football happened; `updated_at`
  says when the database learned about it. Watermarks must use processing time.
- **Watermark trap.** A row can become visible *after* an ingestion run while carrying a
  timestamp *older* than that run's watermark. The simulator produces this on purpose.
- **Determinism enables late data.** Because a match's randomness is keyed by `match_id`,
  stats generated a week later are identical to what the events implied.
- **Transactions as a unit of business work.** One week = one commit; advisory lock prevents
  concurrent runs from double-simulating a week.
- **Supabase specifics.** Custom schema (not exposed by PostgREST), session pooler, and
  `prepare_threshold=None` so the connection is safe behind a pooler.

## Open items carried forward
- Create a **read-only role** for Spark ingestion (Phase 4).
- `apply-evolution` (E001) has **not** been applied to Supabase yet: apply it mid-way
  through Phase 4/5 to exercise schema evolution on a live pipeline.
- Hard deletes are not simulated (documented limitation).
