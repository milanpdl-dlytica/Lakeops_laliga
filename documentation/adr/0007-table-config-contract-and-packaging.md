# 0007. Table configuration contract and platform library packaging

- **Status:** Accepted
- **Date:** 2026-12-23
- **Phase:** 3

## Context
Ingestion must be configuration-driven: adding a table should be a reviewed data change,
not new code. Mistakes in configuration (typos, contradictory settings) are cheap to catch
before a job starts and expensive to catch after a 10-minute Spark run, or never, if the
job "succeeds" with wrong semantics. The library must also run identically on the Spark
driver and on executors.

## Decisions

### 1. One YAML file per table, validated by strict Pydantic models
- `conf/tables/<name>.yaml`, `name` must equal the file name; one target per config.
- Models are `extra="forbid"` (typos are errors) and `frozen` (jobs cannot mutate config).
- YAML is read with `yaml.safe_load` (tags cannot construct Python objects).
- The loader reports **every** problem in **every** file in one error.

### 2. Semantics encoded as cross-field rules
| Rule | Prevents |
|---|---|
| `full` forbids a watermark; `append`/`merge` require one | an "incremental" full load / a load that can't be incremental |
| `merge` requires `merge_mode`, `keys`, `dedupe_order_by` | MERGE without ON condition; MERGE failing on duplicate source rows |
| `merge_mode` only with `merge` | believing an append is copy-on-write |
| `append` with `lookback > 0` requires `keys` | duplicate rows from re-reading the overlap |
| `lookback` in [0, 30 days] | negative/unbounded re-reads |
| projection must include key / watermark / order columns | selecting away a column the load depends on |
| no `format-version` / `write.*.mode` in `target.properties` | properties contradicting the `load` section |
| table `spark.conf` cannot set `spark.master`, catalog, executor, driver, jars keys | one table changing the environment |
| bucket/truncate need `width`, others must not have it | invalid partition DDL |
| `format_version: 2` only | v3 tables PyIceberg (Copilot) may not read |

### 3. Secrets never in configs
Configs reference a connection by name; `LAKEHOUSE_CONNECTION_<NAME>_URL` supplies it at
run time. Parsing errors list problems without echoing the URL. The password is exposed
only in `jdbc_properties()`.

### 4. Library without a pyspark dependency
`lakehouseops` depends on pydantic, pyyaml, structlog, typer. `common.spark` imports pyspark
lazily. Config validation and unit tests run on any machine (no Java); the Copilot can reuse
the models without Spark.

### 5. Packaging into the Spark image
- Build context = repository root, guarded by an allow-list `.dockerignore` (no `.env`).
- `uv sync --frozen --package lakehouseops` into `/opt/venv` (dependencies layer first,
  then source). The uv-managed interpreter is `EXTERNALLY-MANAGED` (PEP 668), so a venv is
  required, not just convenient.
- `PYSPARK_PYTHON` / `PYSPARK_DRIVER_PYTHON` = `/opt/venv/bin/python` → driver and
  executors import the same locked library. The `check` job verifies this on the cluster.
- Table configs are baked into the image (`/opt/lakehouse/conf/tables`) for immutable
  deployments; Compose mounts the repo's `conf/tables` over them for the dev loop.
- spark-submit target: `/opt/lakehouse/jobs/spark_entrypoint.py <command>`.

## Consequences
- Changing library code requires an image rebuild (and recreating workers) before jobs see
  it. Changing YAML in Compose does not.
- Bronze `keys` are the source surrogate keys; a Bronze row version is `(keys, watermark
  column)`. Business-key deduplication belongs to Silver.
- New Typer gotcha recorded: a Typer app with one command collapses into it unless it has a
  callback; `test_job_cli.py` guards this.
