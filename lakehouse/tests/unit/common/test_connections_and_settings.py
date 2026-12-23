from __future__ import annotations

import pytest

from lakehouseops.common.connections import connection_env_var, resolve_postgres_connection
from lakehouseops.common.exceptions import ConnectionNotConfiguredError
from lakehouseops.common.settings import PlatformSettings

VAR = "LAKEHOUSE_CONNECTION_SUPABASE_LALIGA_URL"


def resolve(url: str):
    return resolve_postgres_connection("supabase_laliga", {VAR: url})


def test_env_var_name_is_derived_from_connection_name():
    assert connection_env_var("supabase_laliga") == VAR


def test_parses_supabase_pooler_url_into_jdbc_parts():
    conn = resolve("postgresql://postgres.ref:pw@aws-0-x.pooler.supabase.com:5432/postgres")
    assert conn.jdbc_url == (
        "jdbc:postgresql://aws-0-x.pooler.supabase.com:5432/postgres?sslmode=require"
    )
    assert conn.jdbc_properties() == {
        "user": "postgres.ref",
        "password": "pw",
        "driver": "org.postgresql.Driver",
    }


def test_password_is_url_decoded_and_never_in_repr():
    conn = resolve("postgresql://u:p%40ss%3Aw0rd@h/db")
    assert conn.password.get_secret_value() == "p@ss:w0rd"
    assert "w0rd" not in repr(conn)


def test_defaults_port_and_honours_sslmode():
    conn = resolve("postgresql://u:p@h/db?sslmode=disable")
    assert (conn.port, conn.ssl_mode) == (5432, "disable")


def test_missing_variable_names_the_variable():
    with pytest.raises(ConnectionNotConfiguredError, match=VAR):
        resolve_postgres_connection("supabase_laliga", {})


def test_invalid_url_lists_all_problems_without_leaking_it():
    with pytest.raises(ConnectionNotConfiguredError) as exc:
        resolve("mysql://:s3cret@/?sslmode=bogus")
    message = str(exc.value)
    for problem in ("scheme", "missing host", "missing user", "missing database", "sslmode"):
        assert problem in message
    assert "s3cret" not in message


def test_platform_settings_from_environment(monkeypatch):
    monkeypatch.setenv("LAKEHOUSE_ENVIRONMENT", "dev")
    monkeypatch.setenv("LAKEHOUSE_TABLE_CONFIG_DIR", "/opt/conf")
    settings = PlatformSettings()
    assert settings.environment == "dev"
    assert str(settings.table_config_dir).replace("\\", "/") == "/opt/conf"
    assert settings.catalog == "lakehouse"


def test_platform_settings_reject_unknown_environment(monkeypatch):
    monkeypatch.setenv("LAKEHOUSE_ENVIRONMENT", "staging")
    with pytest.raises(ValueError, match="local"):
        PlatformSettings()
