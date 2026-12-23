# Phase 0 - Foundation

- **Status:** ✅ Complete (2026-12-23)
- **Goal:** a repository where every later phase can add code with consistent tooling,
  tests, secret hygiene and documentation.

## What was built

```
Lakeops_laliga/
├── pyproject.toml          # uv workspace root: dev deps, ruff + pytest config
├── uv.lock                 # pinned, reproducible dependency set
├── .python-version         # 3.12 (host has 3.15, which PySpark does not support)
├── .env.example            # documented configuration; real .env is git-ignored
├── .gitignore              # python + secrets (.env, connection.txt, keys)
├── .gitattributes          # LF line endings (scripts must run in Linux containers)
├── .pre-commit-config.yaml # ruff, private-key detection, refuse .env commits
├── CLAUDE.md               # project rules for the AI pair programmer
├── PROJECT_STATUS.md       # live progress tracker
└── documentation/          # this folder
```

## Key decisions
- [ADR-0001](../adr/0001-record-architecture-decisions.md) record decisions as ADRs.
- [ADR-0002](../adr/0002-repository-layout-and-tooling.md) one repo, uv workspace, one
  package per runtime, Python 3.12.

## Concepts worth understanding
- **Workspace vs package:** the root is *not* an installable package (`tool.uv.package =
  false`); it only holds shared tooling. Each member (`simulator/`, later the platform
  library) is a real package with its own `pyproject.toml`.
- **`src/` layout:** code lives in `simulator/src/laliga_simulator`, so tests import the
  *installed* package, not files that happen to be next to them. That catches packaging
  bugs (e.g. SQL files missing from the wheel) early.
- **Secrets:** configuration comes from environment variables (12-factor). Locally they
  are loaded from `.env`; `SecretStr` keeps the password out of logs and `repr()`.

## How to verify
```powershell
uv sync                      # create .venv with Python 3.12 + all deps
uv run ruff check .          # lint
uv run ruff format --check . # formatting
uv run pytest -m "not integration"
```

## Deferred from the original Phase 0 plan
The Spark/Iceberg/catalog/RustFS **compatibility spike** moved to Phase 2, where the
infrastructure it needs is built. ADRs for versions and the catalog are written there.
