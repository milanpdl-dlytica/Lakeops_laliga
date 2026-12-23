# Project status

_Last updated: 2026-12-23_

## Current phase
**Phase 1 - Source system: ✅ complete.** Next: **Phase 2 - Core infrastructure** (awaiting approval).

## Done
- [x] Phase 0 - Foundation: uv workspace (Python 3.12), ruff, pytest, pre-commit,
      documentation structure, ADR-0001, ADR-0002.
- [x] Phase 1 - Source system: `laliga` schema (6 tables) on Supabase, deterministic weekly
      simulator with duplicates, corrections, late/backdated rows, postponements, SCD
      updates, schema-evolution scenario. ADR-0003. 1,521 unit + 9 integration tests green.
      Supabase seeded and matchweeks 1-3 simulated.

## Next (Phase 2 proposal)
- Raise Docker/WSL2 memory (`.wslconfig`), define the resource budget per container.
- Docker Compose: RustFS, Iceberg REST catalog + Postgres, Spark master + workers.
- Compatibility spike: PySpark writes/reads an Iceberg table via the catalog on RustFS.
- ADRs: version matrix, catalog choice, Spark submission mode.
- Container internals lab: namespaces, cgroups v2, CPU/memory limits.

## Risks / open questions
| Item | Impact | Plan |
|---|---|---|
| Docker VM has ~8 GB of 16 GB RAM | full stack may not fit | `.wslconfig` memory=11GB, Compose profiles |
| Spark standalone can't run Python in cluster mode | requirement conflict | client mode in Compose, cluster mode on K8s (ADR in Phase 2) |
| RustFS maturity / STS support | catalog credential vending | static credentials; verify in spike |
| Ingestion uses `postgres` superuser-like role | least privilege | read-only role in Phase 4 |
| Repo on Windows drive (`D:`) | slow bind mounts in Phase 2 | evaluate moving to WSL2 filesystem |
