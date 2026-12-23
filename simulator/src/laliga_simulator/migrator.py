"""Minimal, Flyway-style SQL migration runner.

Why not Supabase CLI / Alembic? We only need ordered, checksummed, transactional SQL files
for one schema; a ~80-line runner is easier to understand than a new tool (ADR-0003).

* ``V###__name.sql`` files under ``sql/migrations`` are applied by ``migrate``.
* ``E###__name.sql`` files under ``sql/evolutions`` are opt-in schema-evolution scenarios.
* Applied versions are recorded in ``laliga_meta.schema_migrations`` with a SHA-256
  checksum; editing an applied file is an error, never silently ignored.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from importlib import resources

import psycopg
import structlog

from laliga_simulator import META_SCHEMA
from laliga_simulator.db import acquire_lock
from laliga_simulator.exceptions import MigrationChecksumError, SimulatorError

log = structlog.get_logger(__name__)

_FILE_PATTERN = re.compile(r"^(?P<version>[VE]\d{3})__(?P<name>[a-z0-9_]+)\.sql$")
MIGRATIONS_DIR = "migrations"
EVOLUTIONS_DIR = "evolutions"


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def parse_filename(filename: str) -> tuple[str, str]:
    match = _FILE_PATTERN.match(filename)
    if match is None:
        raise SimulatorError(f"invalid migration file name: {filename!r}")
    return match["version"], match["name"]


def discover(directory: str) -> list[Migration]:
    """Load migrations packaged under ``laliga_simulator/sql/<directory>``, sorted by version."""
    root = resources.files("laliga_simulator") / "sql" / directory
    migrations = []
    for entry in root.iterdir():
        if not entry.name.endswith(".sql"):
            continue
        version, name = parse_filename(entry.name)
        # normalise line endings so the checksum is identical on Windows and Linux
        sql = entry.read_text(encoding="utf-8").replace("\r\n", "\n")
        migrations.append(Migration(version=version, name=name, sql=sql))
    migrations.sort(key=lambda m: m.version)
    versions = [m.version for m in migrations]
    if len(versions) != len(set(versions)):
        raise SimulatorError(f"duplicate migration versions in {directory}: {versions}")
    return migrations


def _ensure_meta_table(conn: psycopg.Connection) -> None:
    conn.execute(f"create schema if not exists {META_SCHEMA}")
    conn.execute(
        f"""
        create table if not exists {META_SCHEMA}.schema_migrations (
            version     text        primary key,
            name        text        not null,
            checksum    text        not null,
            applied_at  timestamptz not null default now()
        )
        """
    )


def applied_versions(conn: psycopg.Connection) -> dict[str, str]:
    rows = conn.execute(
        "select version, checksum from laliga_meta.schema_migrations order by version"
    ).fetchall()
    return {version: checksum for version, checksum in rows}


def apply(conn: psycopg.Connection, migrations: list[Migration]) -> list[str]:
    """Apply pending migrations atomically. Returns the versions that were applied."""
    newly_applied: list[str] = []
    with conn.transaction():
        acquire_lock(conn)
        _ensure_meta_table(conn)
        already = applied_versions(conn)
        for migration in migrations:
            recorded = already.get(migration.version)
            if recorded is not None:
                if recorded != migration.checksum:
                    raise MigrationChecksumError(
                        f"{migration.version} was modified after being applied; "
                        "add a new migration instead of editing an applied one"
                    )
                continue
            log.info("applying_migration", version=migration.version, name=migration.name)
            conn.execute(migration.sql)  # no params -> multi-statement script is allowed
            conn.execute(
                "insert into laliga_meta.schema_migrations (version, name, checksum) "
                "values (%s, %s, %s)",
                (migration.version, migration.name, migration.checksum),
            )
            newly_applied.append(migration.version)
    return newly_applied
