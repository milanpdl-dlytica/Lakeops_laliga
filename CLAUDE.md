# CLAUDE.md - LakehouseOps project instructions

## Working agreement
- The user is learning: explain purpose and architectural position **before** implementing,
  show the folder structure before adding files, explain data flow between modules.
- **One phase at a time.** Finish, test, document, then stop and wait for approval.
- Never assume a service/API works: test it. Never silently skip errors or DQ failures.
- Check version compatibility (Spark ↔ Iceberg ↔ Scala ↔ Java ↔ Python ↔ Airflow ↔ catalog)
  against current release notes before pinning. Do not invent config properties or APIs.
- Avoid over-engineering: add an abstraction only when there is a second use or a test seam.

## Documentation duties (every phase)
- `documentation/phases/phase-NN-<name>.md`: goal, structure, data flow, verification
  evidence, lessons, open items.
- `documentation/adr/NNNN-*.md` for significant decisions (template `0000-template.md`).
- Update `documentation/README.md` index and `PROJECT_STATUS.md`.

## Commands
```powershell
uv sync
uv run ruff check . ; uv run ruff format --check .
uv run pytest -m "not integration"     # unit
uv run pytest -m integration           # needs Docker
uv run laliga-sim --help
```

## Local infrastructure
```bash
docker compose -f infra/compose/compose.yaml up -d --build
MSYS_NO_PATHCONV=1 docker compose -f infra/compose/compose.yaml run --rm spark-client /opt/lakehouse/smoke/iceberg_smoke.py
```
- In Git Bash always prefix container paths with `MSYS_NO_PATHCONV=1`.
- Re-run the smoke test after ANY version/config change; it must pass with 0 exceptions logged.
- Versions are pinned in ADR-0004; never use floating tags.
- Iceberg SQL: always fully qualified names `lakehouse.<namespace>.<table>`.
- `DROP TABLE ... PURGE` relies on `rest-catalog-purge=true` (catalog deletes files).
- Never run `docker compose down -v` without the user's approval (deletes lakehouse data).

## Platform library (lakehouseops)
- Table configs: `conf/tables/<name>.yaml`; validate with `uv run lakehouse-config validate --dir conf/tables`.
- After changing `lakehouse/src`, rebuild the Spark image AND recreate workers
  (`docker compose ... up -d`) before running jobs; verify with
  `... run --rm spark-client /opt/lakehouse/jobs/spark_entrypoint.py check`.
- Library must not import pyspark at module level (only `common.spark`, lazily).
- Secrets: configs name a connection; credentials come from `LAKEHOUSE_CONNECTION_<NAME>_URL`.

## Conventions
- Python 3.12, uv workspace (members listed in root `pyproject.toml`), `src/` layout.
- Type hints everywhere; Pydantic for config; `structlog` for logging; domain exceptions
  per package, mapped to exit codes at the CLI edge.
- All SQL for a component lives in its repository module.
- Tests: `tests/unit` (no I/O) and `tests/integration` (`@pytest.mark.integration`,
  testcontainers). Never run automated tests against Supabase.
- Airflow DAGs only orchestrate; transformation logic lives in the platform library.

## Secrets / safety
- Secrets only via environment / `.env` (git-ignored). Never print or commit them.
- `SUPABASE_DB_URL` uses the Supabase **session pooler (5432)**.
- Destructive actions (`laliga-sim reset`, Iceberg `expire_snapshots`,
  `remove_orphan_files`, dropping tables) require explicit user approval.

## Source system facts
- Schema `laliga` on Supabase; migration bookkeeping in `laliga_meta.schema_migrations`.
- Fact tables' natural keys are intentionally NOT unique (duplicates by design).
- Watermark column: `updated_at` (trigger-maintained). Late rows are backdated on purpose.
