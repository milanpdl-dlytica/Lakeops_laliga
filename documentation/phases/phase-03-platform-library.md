# Phase 3 - Core platform library and table configuration contract

- **Status:** ✅ Complete (2026-12-23)
- **Goal:** the shared foundation every Spark job builds on, and a validated YAML contract
  that describes each table so ingestion (Phase 4) is configuration-driven.

## Architectural position

```
Airflow ─▶ spark-submit /opt/lakehouse/jobs/spark_entrypoint.py <command>
                  │
                  ▼
        lakehouseops.jobs.cli      thin: settings, logging context, exit codes
                  │
      ┌───────────┴─────────────┐
      ▼                         ▼
 lakehouseops.config      lakehouseops.common
 (YAML → TableConfig)     (settings, connections, log, spark, exceptions)
      ▲
 conf/tables/*.yaml   ← reviewed data, validated in pre-commit + unit tests + at job start
```

## Structure

```
lakehouse/                               workspace member, package `lakehouseops`
├── pyproject.toml                       pydantic, pydantic-settings, pyyaml, structlog, typer
├── spark_entrypoint.py                  launcher copied to /opt/lakehouse/jobs/
├── src/lakehouseops/
│   ├── common/
│   │   ├── settings.py                  LAKEHOUSE_ENVIRONMENT, _CATALOG, _TABLE_CONFIG_DIR, _LOG_*
│   │   ├── connections.py               LAKEHOUSE_CONNECTION_<NAME>_URL → JDBC url/properties
│   │   ├── log.py                       structlog JSON + bind_run_context()
│   │   ├── exceptions.py                LakehouseError, ConfigError, ConnectionNotConfiguredError
│   │   └── spark.py                     build_spark_session() (lazy pyspark import)
│   ├── config/
│   │   ├── models.py                    TableConfig and its sections
│   │   ├── loader.py                    load_table_configs() → TableRegistry
│   │   └── cli.py                       `lakehouse-config validate|show`
│   └── jobs/cli.py                      `check` (Phase 4 adds `ingest`)
└── tests/unit/                          57 tests
conf/tables/                             6 Bronze configs
```

## The contract (one YAML per table)

```yaml
name: bronze_laliga_player_eod          # must equal file name
source:                                 # postgres | iceberg (discriminated union)
  type: postgres
  connection: supabase_laliga           # → LAKEHOUSE_CONNECTION_SUPABASE_LALIGA_URL
  schema: laliga
  table: player_eod
  jdbc: {partition_column: eod_id, num_partitions: 4}
target:
  namespace: bronze
  table: laliga_player_eod
  partition_by: [{column: _ingested_at, transform: day}]
keys: [eod_id]
load:
  strategy: append                      # full | append | merge
  watermark: {column: updated_at, lookback: P7D}
  # merge only: merge_mode (copy-on-write | merge-on-read), dedupe_order_by
spark:
  conf: {spark.sql.shuffle.partitions: "4"}   # table-level tuning only
quality:
  rules: [{type: not_null, columns: [eod_id, snapshot_date, player_id, updated_at]}]
  on_error: fail                        # fail | quarantine
```
All rules and the mistakes they prevent: [ADR-0007](../adr/0007-table-config-contract-and-packaging.md).

### Bronze configs

| Config | Strategy | Keys | Notes |
|---|---|---|---|
| `bronze_laliga_teams` | full | team_id | 20 static rows |
| `bronze_laliga_players` | append | player_id | SCD updates arrive as new versions |
| `bronze_laliga_matches` | append | match_id | status transitions |
| `bronze_laliga_match_events` | append | event_id | assist corrections |
| `bronze_laliga_player_match_stats` | append | stat_id | duplicates kept (raw) |
| `bronze_laliga_player_eod` | append | eod_id | parallel JDBC read (4 ranges) |

All incremental configs use `updated_at` with `lookback: P7D` (late rows are backdated to
the previous weekly run) and are partitioned by `day(_ingested_at)`.

## Verification

| Check | Result |
|---|---|
| Unit tests (contract rules, loader, connections, settings, CLI routing) | 57 passed |
| Whole repository (incl. simulator unit + integration) | 1,587 passed |
| `lakehouse-config validate` on repo configs | 6 valid |
| Image build: library installed from `uv.lock`, imports | ✅ `lakehouseops 0.1.0` |
| No `.env` / `connection.txt` inside the image | ✅ none found |
| `check` job on the cluster: configs, catalog, same library on executors | ✅ JSON logs, exit 0 |
| `check` with missing config dir | ✅ `check_failed`, exit 1 |
| Phase 2 smoke test after switching Python to the venv | ✅ 0 exceptions |

## Problems found and fixed

| Symptom | Root cause | Fix |
|---|---|---|
| `invalid YAML: mapping values are not allowed` | unquoted `:` in a description (my config) | quote; the loader pinpointed file/line/column |
| `Got unexpected extra argument(s) (check)` | Typer collapses a one-command app | `@app.callback()`; structural test |
| First two CLI tests passed while the bug existed | `--help` is eager and hides argument errors | test the command structure (`TyperGroup`) instead; verified red → green |
| `import click` failed in tests | Typer 0.29 vendors Click (`typer._click`) | use `typer.core.TyperGroup` |
| Pytest collision risk with two `tests/unit` trees | default import mode uses basenames | `--import-mode=importlib` |
| `common/logging.py` could shadow stdlib | module name | renamed to `log.py` |

## Lessons
- A test must be seen failing for the right reason before it counts.
- Exit code 0 is not evidence: read the output (the first `check` run "passed" with an empty
  grep).
- Validate at the edge: configuration errors cost milliseconds in pre-commit, minutes in Spark.

## Open items carried forward
- Postgres JDBC driver jar is not in the image yet (needed by Phase 4 ingestion).
- Supabase read-only role for ingestion (Phase 4).
- Silver/Gold configs (Phases 5/6) will use `source.type: iceberg` and `strategy: merge`.
