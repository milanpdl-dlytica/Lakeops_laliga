"""Command-line interface: `uv run laliga-sim --help`."""

from __future__ import annotations

from typing import Annotated

import typer
from pydantic import ValidationError

from laliga_simulator import migrator
from laliga_simulator.db import connect
from laliga_simulator.exceptions import SeasonCompleteError, SimulatorError
from laliga_simulator.logging_config import configure_logging
from laliga_simulator.repository import SourceRepository
from laliga_simulator.seeding import seed_source
from laliga_simulator.settings import SimulatorSettings
from laliga_simulator.simulation import WeeklySimulator

app = typer.Typer(no_args_is_help=True, help="Mock La Liga source system (Supabase/PostgreSQL).")


def _settings() -> SimulatorSettings:
    try:
        return SimulatorSettings()  # type: ignore[call-arg]  # populated from env / .env
    except ValidationError as exc:
        typer.secho(f"Invalid configuration:\n{exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


def _fail(exc: SimulatorError) -> typer.Exit:
    typer.secho(f"{type(exc).__name__}: {exc}", fg=typer.colors.RED, err=True)
    return typer.Exit(code=1)


@app.callback()
def main(
    log_level: Annotated[str, typer.Option(help="DEBUG, INFO, WARNING, ERROR")] = "INFO",
    log_json: Annotated[bool, typer.Option(help="Emit JSON logs")] = False,
) -> None:
    configure_logging(log_level.upper(), json_output=log_json)


@app.command()
def migrate() -> None:
    """Create/upgrade the laliga schema (applies pending V### migrations)."""
    with connect(_settings()) as conn:
        try:
            applied = migrator.apply(conn, migrator.discover(migrator.MIGRATIONS_DIR))
        except SimulatorError as exc:
            raise _fail(exc) from exc
    typer.echo(f"applied: {applied or 'nothing (up to date)'}")


@app.command()
def seed() -> None:
    """Insert clubs, fictional squads and the full 380-match fixture list."""
    settings = _settings()
    with connect(settings) as conn:
        try:
            report = seed_source(conn, settings)
        except SimulatorError as exc:
            raise _fail(exc) from exc
    typer.echo(f"seeded: {report}")


@app.command("simulate-week")
def simulate_week(
    weeks: Annotated[int, typer.Option(min=1, max=38, help="Matchweeks to simulate")] = 1,
) -> None:
    """Simulate the next matchweek(s). Each week is committed atomically."""
    settings = _settings()
    with connect(settings) as conn:
        simulator = WeeklySimulator(conn, settings)
        for _ in range(weeks):
            try:
                report = simulator.run_next_week()
            except SeasonCompleteError as exc:
                typer.echo(str(exc))
                return
            except SimulatorError as exc:
                raise _fail(exc) from exc
            typer.echo(f"matchweek {report.matchweek}: {report}")


@app.command("apply-evolution")
def apply_evolution() -> None:
    """Apply schema-evolution scenarios (E###), e.g. new `expected_goals` column."""
    with connect(_settings()) as conn:
        try:
            applied = migrator.apply(conn, migrator.discover(migrator.EVOLUTIONS_DIR))
        except SimulatorError as exc:
            raise _fail(exc) from exc
    typer.echo(f"applied: {applied or 'nothing (up to date)'}")


@app.command()
def status() -> None:
    """Show row counts, next matchweek and applied migrations."""
    settings = _settings()
    with connect(settings) as conn:
        repo = SourceRepository(conn)
        try:
            repo.ensure_migrated()
        except SimulatorError as exc:
            raise _fail(exc) from exc
        typer.echo(f"migrations: {list(migrator.applied_versions(conn))}")
        typer.echo(f"next matchweek: {repo.next_matchweek(settings.season)}")
        for table, count in repo.table_counts().items():
            typer.echo(f"  laliga.{table:<20} {count:>8}")


@app.command()
def reset(
    yes: Annotated[bool, typer.Option("--yes", help="Confirm dropping all source data")] = False,
) -> None:
    """DROP the laliga and laliga_meta schemas. Destructive; requires --yes."""
    if not yes:
        typer.secho("Refusing to drop data without --yes", fg=typer.colors.YELLOW, err=True)
        raise typer.Exit(code=1)
    with connect(_settings()) as conn, conn.transaction():
        conn.execute("drop schema if exists laliga cascade")
        conn.execute("drop schema if exists laliga_meta cascade")
    typer.echo("dropped schemas laliga, laliga_meta")
