# Phase 2 - Core infrastructure, compatibility spike, container internals

- **Status:** ✅ Complete (2026-12-23)
- **Goal:** prove that Spark, Iceberg, the catalog and object storage work together with
  pinned versions before writing ingestion code, and understand how containers are isolated
  and limited.

## Architectural position
This phase builds the storage + catalog + compute layers from the
[architecture overview](../architecture/overview.md). Airflow, monitoring and the copilot
come later; they will join the same `lakehouse` network.

```
               spark-client (driver, client mode, per job)
                    │ spark://spark-master:7077
     spark-master ──┴── spark-worker-1, spark-worker-2 (executors)
                    │
        REST /catalog (metadata)        S3 requests signed by Lakekeeper
                    ▼                                  ▼
             lakekeeper ── catalog-db            rustfs  s3://lakehouse/warehouse/
```

## Structure

```
infra/
├── docker/spark/Dockerfile        # official Spark 4.1.3 + Python 3.12 + Iceberg 1.12 jars (sha256-pinned)
├── compose/
│   ├── compose.yaml               # 7 services + 1 on-demand client, limits, healthchecks
│   ├── .env.example               # infra secrets template (.env is git-ignored)
│   ├── init/bootstrap.sh          # idempotent: bucket → catalog bootstrap → warehouse
│   └── spark/
│       ├── spark-defaults.conf    # environment config: master URL, catalog, remote signing
│       └── submit.sh              # spark-submit wrapper (client mode, advertises driver IP)
└── smoke/iceberg_smoke.py         # compatibility spike = permanent health check
```

**Image vs configuration:** the image contains software only; everything environment-specific
is mounted. Kubernetes will reuse the image with a different `spark-defaults.conf`.

## Decisions
- [ADR-0004](../adr/0004-version-matrix.md) Spark 4.1.3, Iceberg 1.12.0, Java 17, Python 3.12.16
- [ADR-0005](../adr/0005-iceberg-catalog-and-storage-access.md) Lakekeeper REST catalog + remote signing
- [ADR-0006](../adr/0006-spark-deployment-mode.md) client mode in Compose, cluster mode on K8s

## Verification

| Check | Result |
|---|---|
| All services healthy; master shows 2 workers, 4 cores, 3072 MB | ✅ |
| Bootstrap idempotent (run twice: "already bootstrapped / already exists") | ✅ |
| Lakekeeper storage validation on warehouse creation (write/read/delete in RustFS) | ✅ |
| Smoke: driver **and** executors run Python 3.12 | ✅ |
| Smoke: namespace via REST catalog | ✅ |
| Smoke: copy-on-write MERGE → 0 delete files, data files rewritten | ✅ |
| Smoke: merge-on-read MERGE → 1 position-delete file | ✅ |
| Smoke: time travel (`VERSION AS OF`), 2 snapshots per table | ✅ |
| Smoke: `rewrite_data_files` procedure | ✅ |
| Smoke: files in `s3://lakehouse/warehouse/` (Parquet data/deletes, Avro manifests, JSON metadata) | ✅ |
| Smoke re-run idempotent, **0 exceptions in logs** | ✅ (~45 s) |
| Container lab: namespaces, cgroup limits, OOM kill, CPU throttling | ✅ [results](../learning/container-internals.md) |

## Problems found and fixed (the valuable part)

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | Official image has Python 3.10 | upstream image is Ubuntu 22.04 | own image adds Python 3.12 (ADR-0004) |
| 2 | `--cores=2` style args | Spark standalone parses `--cores 2` tokens only | separate list items |
| 3 | master "unhealthy" while working | RPC binds container IP, probe used `localhost` | probe `spark-master:7077` |
| 4 | `can't open file 'C:/Program Files/Git/opt/...'` | Git Bash path conversion | `MSYS_NO_PATHCONV=1` |
| 5 | `DROP TABLE … PURGE` failed on re-run | Spark deletes files itself after drop; signer refuses | `rest-catalog-purge=true` (Iceberg 1.12) |
| 6 | `CatalogNotFoundException: smoke` in logs | short table name tried as catalog first | fully qualified names |
| 7 | RustFS `PUT bucket` on existing bucket → 200 | differs from AWS (409) | bootstrap accepts both |

Not needed after testing: the AWS SDK checksum workaround (RustFS 1.0.7 accepts default
checksums).

## Resource budget (Docker VM ≈ 8 GB)

| Service | CPUs | Memory |
|---|---|---|
| rustfs | 1.0 | 512 MiB |
| catalog-db | 0.5 | 256 MiB |
| lakekeeper | 0.5 | 256 MiB |
| spark-master | 0.5 | 768 MiB |
| spark-worker ×2 | 2.0 each | 2048 MiB each |
| spark-client (per job) | 1.0 | 1536 MiB |
| **worst case** | **7.5** | **≈ 7.4 GiB** |

Airflow (Phase 7) will not fit on top; raise the VM to ~11 GB first
([runbook](../runbooks/local-infrastructure.md#giving-docker-more-memory-recommended-before-phase-7)).

## Open items carried forward
- Lakekeeper `signer.uri`/`signer.endpoint` deprecation warnings: upstream, re-check on upgrade.
- Remote-signing tamper resistance on RustFS unverified (fine for single-tenant local use).
- No authentication on Lakekeeper (`allow-all`) locally; OIDC in the Kubernetes phase.
- Monitoring stack moved to Phase 8 (needs real jobs to observe).
