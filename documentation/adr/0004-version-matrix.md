# 0004. Version matrix: Spark 4.1.3 + Iceberg 1.12.0 + Java 17 + Python 3.12

- **Status:** Accepted
- **Date:** 2026-12-23
- **Phase:** 2

## Context
Spark, Iceberg, Scala, Java and Python must line up exactly. A wrong Iceberg runtime
artifact fails at runtime with class-loading errors; a Python minor mismatch between the
driver and executors makes PySpark refuse to run. Versions were checked against the
registries on 2026-12-23, not taken from memory.

| Fact (verified) | Source |
|---|---|
| Latest Spark is 4.2.0 (Jul 2026); 4.1.3 is the latest 4.1 patch | release notes, Docker Hub tags |
| Iceberg 1.12.0 is latest; ships runtimes for Spark 3.5, 4.0, **4.1**; **no 4.2 runtime** | iceberg.apache.org/releases, Maven Central metadata |
| `apache/spark:4.1.3-scala2.13-java17-python3-ubuntu` ships **Python 3.10.12**, Ubuntu 22.04, OpenJDK 17.0.19, Hadoop client 3.4.2 | ran the image |
| Python 3.10 reached end of life in Oct 2026 | Python release schedule |
| Lakekeeper latest is v0.15.3 (2026-12-11) | GitHub releases, quay.io |
| RustFS 1.0 GA (Sep 2026); 1.1.0 released 2026-12-18; 1.0.7 latest 1.0.x | GitHub releases, Docker Hub |

## Decision

| Component | Version | Artifact |
|---|---|---|
| Spark | **4.1.3** (Scala 2.13) | base image `apache/spark:4.1.3-scala2.13-java17-python3-ubuntu` |
| Java | **17** (in base image) | |
| Python | **3.12.16**, driver and executors | added to our image via uv (python-build-standalone) |
| Iceberg | **1.12.0** | `iceberg-spark-runtime-4.1_2.13`, `iceberg-aws-bundle` (S3FileIO) |
| Catalog | **Lakekeeper v0.15.3** | `quay.io/lakekeeper/catalog:v0.15.3` (ADR-0005) |
| Object storage | **RustFS 1.0.7** | `rustfs/rustfs:1.0.7` |
| Catalog DB | PostgreSQL 17 | `postgres:17-alpine` |

Our image `lakehouseops/spark:4.1.3-iceberg1.12.0-py3.12` = base + Python 3.12 + Iceberg
jars downloaded at build time with **pinned SHA-256 checksums** (verified against Maven
Central SHA-1). No `--packages` at runtime: reproducible, works offline, nothing unverified
reaches the cluster.

### Rejected
- **Spark 4.2.0:** no published Iceberg runtime yet.
- **Python 3.10 (image default):** end of life; would also force the whole repo to 3.10.
- **RustFS 1.1.0:** five days old at decision time; prefer the settled 1.0.x line, upgrade
  after the smoke test passes on it.
- **Floating tags (`latest`, `latest-main`):** never; upstream examples use them, we pin.

## Consequences
- Every PySpark job (and the future platform library) targets Python 3.12 and Spark 4.1 APIs.
- Upgrades are a one-line change in the Dockerfile/compose plus a green
  `infra/smoke/iceberg_smoke.py` run.
- Watch items on upgrade: Lakekeeper 0.15.3 pushes `signer.uri` / `signer.endpoint`, which
  Iceberg 1.12 logs as deprecated (harmless today).
- AWS SDK v2 request checksums: RustFS 1.0.7 accepted all writes **without**
  `AWS_REQUEST_CHECKSUM_CALCULATION=when_required`, so the workaround is not applied. The
  smoke test would catch a regression.
