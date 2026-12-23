# Platform architecture overview

```
                    weekly                   JDBC (session pooler, SSL)
 Source simulator ─────────► Supabase Postgres  ◄───────────────────────┐
                              schema laliga                              │
┌──────────────────────────── Orchestration ────────────────────────────┼──┐
│ Airflow: schedules, retries, backfills, DQ gates. Submits jobs only.   │  │
└──────────────┬─────────────────────────────────────────────────────────┼──┘
               │ spark-submit                                            │
┌──────────────▼──────────────── Compute ────────────────────────────────┴──┐
│ Spark  →  platform library (config-driven)                                 │
│   ingest  Postgres → Bronze   │   refine  Bronze → Silver (+ quarantine)   │
│   publish Silver → Gold                                                    │
└──────────────┬───────────────────────────────┬─────────────────────────────┘
               │ table metadata (REST)         │ data + metadata files (S3 API)
     Iceberg REST catalog (+ Postgres)     RustFS object storage
               ▲ read-only (PyIceberg)
     Maintenance Copilot (FastAPI): metadata → deterministic rules →
     recommendations + Spark code; OpenAI explains; human approves; Airflow executes
     Monitoring: Prometheus + Grafana + structured JSON logs
```

## Responsibilities

| Layer | Decides | Never does |
|---|---|---|
| Airflow | *when* something runs, retries, dependencies | transformations |
| Spark jobs | *what* happens to data | know whether they run on Compose or Kubernetes |
| YAML table configs | *which* tables, keys, strategies | contain code |
| Iceberg catalog | *where* each table's current metadata is | store data |
| RustFS | the bytes | know about tables |
| Copilot | *recommends* maintenance | execute destructive operations without approval |

## Medallion layers

| Layer | Write mode | Contents |
|---|---|---|
| Bronze | append-only | every version of every source row + `_batch_id`, `_ingested_at`, `_source_table`, `_source_watermark` |
| Silver | MERGE (CoW for `matches`, MoR for `player_match_stats`), append for snapshots | deduplicated, validated, standardised; failures to `quarantine_*` |
| Gold | aggregates | top scorers / assists / chances created, player and team performance |

## Compatibility risks: outcome of the Phase 2 spike
Resolved (see [phase 2](../phases/phase-02-core-infrastructure.md), ADR-0004..0006):
1 ✅ runtime `4.1_2.13` matches · 2 ✅ Java 17 · 3 ✅ Python 3.12 via own image ·
4 ✅ S3FileIO + path-style · 5 ✅ checksum workaround not needed for RustFS 1.0.7 ·
6 ✅ remote signing instead of STS · 7 ✅ client mode in Compose (ADR-0006) ·
8 ⏳ Airflow (Phase 7) · 9 ✅ tables created as format v2 · 10 ✅ session pooler (Phase 1) ·
11 ⏳ raise WSL2 memory before Phase 7.

Original list:
1. `iceberg-spark-runtime-<spark-minor>_<scala>` must match Spark exactly.
2. Spark 4 requires Java 17+.
3. PySpark client, driver and executors share Spark version and Python minor (3.12).
4. Prefer Iceberg `S3FileIO` over Hadoop S3A; path-style access for RustFS.
5. Newer AWS SDK v2 default checksums can be rejected by S3-compatible stores.
6. RustFS may not support STS / credential vending → static credentials.
7. **Spark standalone does not support cluster deploy mode for Python apps** → client mode
   in Compose, true cluster mode on Kubernetes.
8. Airflow 3 architecture differs from Airflow 2 tutorials.
9. PyIceberg vs table format v3 → start with format-version 2.
10. Supabase: use the session pooler (5432), not the transaction pooler (6543).
11. Windows host: Docker runs in the WSL2 VM, which currently has ~8 GB; raise it via
    `%UserProfile%\.wslconfig` before Phase 2. Keep LF line endings (`.gitattributes`).
