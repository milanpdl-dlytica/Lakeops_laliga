# Project status

_Last updated: 2026-12-23_

## Current phase
**Phase 3 - Core platform library: ✅ complete.** Next: **Phase 4 - Bronze ingestion framework**
(awaiting approval).

## Done
- [x] Phase 0 - Foundation: uv workspace (Python 3.12), ruff, pytest, pre-commit,
      documentation structure, ADR-0001, ADR-0002.
- [x] Phase 1 - Source system: `laliga` schema (6 tables) on Supabase, deterministic weekly
      simulator, ADR-0003. Supabase seeded, matchweeks 1-3 simulated.
- [x] Phase 2 - Core infrastructure: Docker Compose with RustFS 1.0.7, Lakekeeper v0.15.3
      (+ Postgres 17), Spark 4.1.3 standalone (master + 2 workers) on a custom image with
      Python 3.12 and Iceberg 1.12.0. Compatibility smoke test green (CoW + MoR MERGE, time
      travel, maintenance procedure, remote signing). Container internals lab done.
      ADR-0004/0005/0006.
- [x] Phase 3 - Platform library `lakehouseops`: settings, named connections, JSON logging,
      exceptions, SparkSession factory; strict Pydantic table contract + loader + CLI;
      6 Bronze configs; library packaged into the Spark image from `uv.lock`; `check` job
      verified on the cluster. ADR-0007. 1,587 tests green.

## Next (Phase 4 proposal)
- Postgres JDBC driver in the image; Supabase read-only role for ingestion.
- Readers (Postgres JDBC incl. parallel ranges), strategies (full, append, merge CoW/MoR),
  Iceberg writer with Bronze metadata columns, factories, ingestion service.
- Watermark store committed atomically with the data; lookback + idempotent overlap.
- `ingest --table <name>` job; integration tests on the Compose stack against simulated weeks
  (duplicates, late/backdated rows, schema evolution E001).

## Risks / open questions
| Item | Impact | Plan |
|---|---|---|
| Docker VM has ~8 GB of 16 GB RAM | Airflow won't fit beside Spark | `.wslconfig` memory=11GB before Phase 7 (runbook) |
| Python `os.cpu_count()` ignores cgroup limits | oversubscribed pools in Python services | configure concurrency explicitly |
| Remote signing tamper resistance on RustFS unverified | multi-tenant safety | single-tenant only; revisit STS later |
| Lakekeeper `allow-all` authz locally | no access control | OIDC in Kubernetes phase |
| Ingestion uses Supabase `postgres` role | least privilege | read-only role in Phase 4 |
| Repo on `D:` (9p mounts in containers) | slow bind mounts | config only via bind mounts; data in volumes |
