"""Named source connections, resolved from the environment at run time.

A table config references a connection by name (``connection: supabase_laliga``); the
credentials live only in ``LAKEHOUSE_CONNECTION_<NAME>_URL``, e.g.

    LAKEHOUSE_CONNECTION_SUPABASE_LALIGA_URL=postgresql://user:pass@host:5432/postgres

so YAML stays secret-free and the same config works in every environment.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlsplit

from pydantic import SecretStr

from lakehouseops.common.exceptions import ConnectionNotConfiguredError

_SSL_MODES = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}


def connection_env_var(name: str) -> str:
    return f"LAKEHOUSE_CONNECTION_{name.upper()}_URL"


@dataclass(frozen=True)
class PostgresConnection:
    name: str
    host: str
    port: int
    database: str
    user: str
    password: SecretStr
    ssl_mode: str = "require"

    @property
    def jdbc_url(self) -> str:
        return f"jdbc:postgresql://{self.host}:{self.port}/{self.database}?sslmode={self.ssl_mode}"

    def jdbc_properties(self) -> dict[str, str]:
        """Spark JDBC options. The only place the password is revealed."""
        return {
            "user": self.user,
            "password": self.password.get_secret_value(),
            "driver": "org.postgresql.Driver",
        }


def resolve_postgres_connection(
    name: str, environ: Mapping[str, str] | None = None
) -> PostgresConnection:
    env = os.environ if environ is None else environ
    var = connection_env_var(name)
    url = env.get(var)
    if not url:
        raise ConnectionNotConfiguredError(
            f"connection '{name}': environment variable {var} is not set"
        )

    parts = urlsplit(url)
    problems = []
    if parts.scheme not in {"postgresql", "postgres"}:
        problems.append(f"scheme must be postgresql:// (got '{parts.scheme}://')")
    if not parts.hostname:
        problems.append("missing host")
    if not parts.username:
        problems.append("missing user")
    if not parts.password:
        problems.append("missing password")
    database = parts.path.lstrip("/")
    if not database:
        problems.append("missing database name")
    ssl_mode = parse_qs(parts.query).get("sslmode", ["require"])[0]
    if ssl_mode not in _SSL_MODES:
        problems.append(f"invalid sslmode '{ssl_mode}'")
    try:
        port = parts.port or 5432
    except ValueError:
        problems.append("invalid port")
        port = 0
    if problems:
        # never echo the URL itself: it contains the password
        raise ConnectionNotConfiguredError(f"connection '{name}' ({var}): " + "; ".join(problems))

    return PostgresConnection(
        name=name,
        host=parts.hostname or "",
        port=port,
        database=database,
        user=unquote(parts.username or ""),
        password=SecretStr(unquote(parts.password or "")),
        ssl_mode=ssl_mode,
    )
