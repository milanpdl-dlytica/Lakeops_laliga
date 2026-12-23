"""Database connection factory."""

from __future__ import annotations

import psycopg

from laliga_simulator.settings import SimulatorSettings

# All simulator writes are serialised with this transaction-scoped advisory lock, so two
# concurrent runs can never simulate the same matchweek twice.
ADVISORY_LOCK_KEY = "laliga-simulator"


def connect(settings: SimulatorSettings) -> psycopg.Connection:
    """Open a connection in autocommit mode.

    Callers group work explicitly with ``conn.transaction()``; autocommit + explicit
    transaction blocks is the idiomatic psycopg 3 pattern and makes transaction
    boundaries visible in the code.

    ``prepare_threshold=None`` disables server-side prepared statements, which keeps the
    connection safe behind PgBouncer/Supavisor poolers.
    """
    return psycopg.connect(
        settings.database_url.get_secret_value(),
        autocommit=True,
        prepare_threshold=None,
        application_name="laliga-simulator",
        connect_timeout=15,
    )


def acquire_lock(conn: psycopg.Connection) -> None:
    """Take the simulator lock for the current transaction (released on commit/rollback)."""
    conn.execute("select pg_advisory_xact_lock(hashtext(%s))", (ADVISORY_LOCK_KEY,))
