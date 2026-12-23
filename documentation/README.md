# LakehouseOps documentation

Start here. Every phase of the project leaves a write-up in `phases/`, every significant
decision leaves an ADR in `adr/`.

| Folder | What lives there | Updated when |
|---|---|---|
| [`architecture/`](architecture/) | Platform overview, data models, data-flow diagrams | Architecture changes |
| [`phases/`](phases/) | One report per phase: goal, what was built, how it was verified, lessons | A phase closes |
| [`adr/`](adr/) | Architecture Decision Records (context → decision → consequences) | A significant decision is made |
| [`runbooks/`](runbooks/) | Step-by-step operating procedures | A component becomes operable |

## Phases

| # | Phase | Status | Report |
|---|---|---|---|
| 0 | Foundation: repo, tooling, docs | ✅ done | [phase-00-foundation.md](phases/phase-00-foundation.md) |
| 1 | Source system: Supabase `laliga` schema + weekly simulator | ✅ done | [phase-01-source-system.md](phases/phase-01-source-system.md) |
| 2 | Core infrastructure (Docker Compose) + compatibility spike + container internals lab | ⏭ next | — |
| 3 | Core platform library: settings, logging, Pydantic table configs | planned | — |
| 4 | Bronze ingestion framework (full / append / MERGE CoW / MERGE MoR, watermarks) | planned | — |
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
