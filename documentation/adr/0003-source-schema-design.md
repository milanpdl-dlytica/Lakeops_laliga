# 0003. Source schema design and migration approach

- **Status:** Accepted
- **Date:** 2026-12-23
- **Phase:** 1

## Context
The lakehouse needs a realistic operational source on Supabase PostgreSQL that exercises
incremental ingestion: new rows, updated rows, duplicates, late-arriving rows and a schema
change. The source must be reproducible so tests and demos are deterministic.

## Decisions

### 1. Six tables in schema `laliga`
`teams`, `players`, `matches`, `match_events`, `player_match_stats`, `player_eod`
(see [source data model](../architecture/source-data-model.md)). A dedicated schema keeps
the data away from Supabase's `public` schema, which PostgREST exposes by default.

### 2. `updated_at` maintained by trigger = the watermark column
Every table has `created_at` and `updated_at`; a `BEFORE UPDATE` trigger sets
`updated_at = now()`, and every table has an index on `updated_at` for incremental reads.
Applications cannot forget to bump it.

*Known limitation:* hard deletes are invisible to a timestamp watermark. The simulator does
not delete; if deletes are needed later, add soft deletes (`deleted_at`) or CDC.

### 3. Fact tables: surrogate PK, natural key deliberately NOT unique
`player_match_stats` (natural key `match_id, player_id`) and `player_eod`
(`snapshot_date, player_id`) accept duplicates, because real feeds resend data. Silver
deduplicates with "latest `updated_at`, then highest surrogate id wins".
Dimension tables enforce their natural keys.

### 4. Corrections update the newest physical row only
Like a real provider, a correction touches one row. Older duplicate rows keep stale values.
This forces downstream dedup to order by `updated_at`, not just pick any row.

### 5. Late rows are backdated to the previous run (the watermark trap)
Stats deferred from week N arrive in run N+1 with `created_at = updated_at =` the moment
their match was marked finished (run N). An ingestion that stored `max(updated_at)` after
run N will never see them with `updated_at > watermark`. Phase 4 must handle this with a
lookback window plus idempotent MERGE. Toggle: `SIM_BACKDATE_LATE_ROWS`.

### 6. Own minimal migration runner
Versioned SQL files (`V###__name.sql`) applied in one transaction under an advisory lock,
recorded with SHA-256 checksums in `laliga_meta.schema_migrations`. Editing an applied file
fails loudly. Schema-evolution scenarios are separate opt-in files (`E###__name.sql`).
*Alternatives:* Supabase CLI migrations (tied to the Supabase project layout and CLI),
Alembic (SQLAlchemy dependency, Python-first) - both heavier than needed for one schema.

### 7. Determinism
All randomness derives from `SIM_SEED` plus a stable key (`week`, `match_id`). A match
produces identical events and stats whenever it is (re)generated, which is how late stats
stay consistent with events written a week earlier.

## Consequences
- Downstream must deduplicate, handle late/backdated rows and a new column. These are the
  learning goals, not accidents.
- Real-world time (`updated_at`) and football time (`kickoff_at`, `snapshot_date`) are
  different axes. Watermarks use the former, business partitioning the latter.
- Ingestion should connect with a read-only role (to be created in Phase 4), not `postgres`.
