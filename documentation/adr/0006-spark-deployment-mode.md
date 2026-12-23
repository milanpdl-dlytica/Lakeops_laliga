# 0006. Spark standalone with client-mode submission in Compose; cluster mode on Kubernetes

- **Status:** Accepted
- **Date:** 2026-12-23
- **Phase:** 2

## Context
The requirements ask for "Spark cluster-mode job submission". Spark's standalone cluster
manager **does not support cluster deploy mode for Python applications**: the driver of a
PySpark app cannot be launched inside the standalone cluster. Kubernetes does support it
(the driver runs as its own pod).

## Options considered
1. **Standalone, client mode from a dedicated submit container** - the driver runs in an
   ephemeral `spark-client` container on the same network; executors connect back to it.
2. **Run Spark on a local Kubernetes (kind/k3d) now** - true cluster mode immediately, but
   adds a whole platform before we have anything to run on it.
3. **Standalone + Scala/Java wrapper** - cluster mode works for JVM apps, but our code is Python.

## Decision
- Compose: standalone master + 2 workers, jobs submitted in **client mode** from the
  `spark-client` container (`infra/compose/spark/submit.sh`), which advertises its own
  container IP as `spark.driver.host`.
- The driver container is created per job and removed afterwards (`docker compose run --rm`),
  so it behaves like a short-lived driver pod. Airflow (Phase 7) will launch it the same way.
- Kubernetes (Phase 11): `spark-submit --master k8s://… --deploy-mode cluster` (or the
  Spark operator) with the **same image and the same job entrypoints**.

## Consequences
- Job code must not depend on where the driver runs: no local file paths, configuration via
  `spark-defaults.conf` and environment only.
- In Compose the driver's resources are the `spark-client` container limits (1 CPU,
  1.5 GiB), not cluster resources. The standalone master does not account for them.
- The requirement "cluster-mode submission" is met on Kubernetes, not in Compose. This is a
  documented, deliberate gap.
