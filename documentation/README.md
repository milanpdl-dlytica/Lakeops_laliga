# LakehouseOps documentation

Start here. Every phase of the project leaves a write-up in `phases/`, every significant
decision leaves an ADR in `adr/`.

| Folder | What lives there | Updated when |
|---|---|---|
| [`architecture/`](architecture/) | Platform overview, data models, data-flow diagrams | Architecture changes |
| [`phases/`](phases/) | One report per phase: goal, what was built, how it was verified, lessons | A phase closes |
| [`adr/`](adr/) | Architecture Decision Records (context → decision → consequences) | A significant decision is made |
| [`runbooks/`](runbooks/) | Step-by-step operating procedures | A component becomes operable |
| [`learning/`](learning/) | Concept labs with real results from our stack | A lab is done |

## Phases

| # | Phase | Status | Report |
|---|---|---|---|
| 0 | Foundation: repo, tooling, docs | ✅ done | [phase-00-foundation.md](phases/phase-00-foundation.md) |
| 1 | Source system: Supabase `laliga` schema + weekly simulator | ✅ done | [phase-01-source-system.md](phases/phase-01-source-system.md) |
| 2 | Core infrastructure (Docker Compose) + compatibility spike + container internals lab | ✅ done | [phase-02-core-infrastructure.md](phases/phase-02-core-infrastructure.md) |
| 3 | Core platform library: settings, logging, Pydantic table configs | ✅ done | [phase-03-platform-library.md](phases/phase-03-platform-library.md) |
| 4 | Bronze ingestion framework (full / append / MERGE CoW / MERGE MoR, watermarks) | ⏭ next | — |
| 5 | Silver: data quality, deduplication, quarantine, schema evolution | planned | — |
| 6 | Gold analytics | planned | — |
| 7 | Airflow orchestration | planned | — |
| 8 | Observability | planned | — |
| 9 | Maintenance Copilot I: metadata collector + deterministic rules | planned | — |
| 10 | Maintenance Copilot II: LLM explanations + approval workflow | planned | — |
| 11 | Kubernetes migration | planned | — |
| 12 | Hardening: CI, failure drills | planned | — |

## Decisions

| ADR | Title | Status |
|---|---|---|
| [0001](adr/0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](adr/0002-repository-layout-and-tooling.md) | Repository layout and tooling (uv workspace) | Accepted |
| [0003](adr/0003-source-schema-design.md) | Source schema design and migration approach | Accepted |
| [0004](adr/0004-version-matrix.md) | Version matrix: Spark 4.1.3, Iceberg 1.12.0, Java 17, Python 3.12 | Accepted |
| [0005](adr/0005-iceberg-catalog-and-storage-access.md) | Lakekeeper REST catalog with remote signing on RustFS | Accepted |
| [0006](adr/0006-spark-deployment-mode.md) | Client mode in Compose, cluster mode on Kubernetes | Accepted |
| [0007](adr/0007-table-config-contract-and-packaging.md) | Table configuration contract and library packaging | Accepted |

## Runbooks and labs
- [Source simulator](runbooks/source-simulator.md)
- [Local infrastructure (Docker Compose)](runbooks/local-infrastructure.md)
- [Lab: container internals](learning/container-internals.md)
