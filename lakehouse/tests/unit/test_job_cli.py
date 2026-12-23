"""The job dispatcher must route `<command>` (Airflow calls it exactly like this)."""

import typer
from typer.core import TyperGroup

from lakehouseops.jobs.cli import app


def test_jobs_are_subcommands_of_a_group():
    # Typer collapses a single-command app into that command unless a callback exists;
    # then `spark_entrypoint.py check` fails with "unexpected extra argument (check)".
    # (--help based tests don't catch this: --help is eager and hides the error.)
    command = typer.main.get_command(app)
    assert isinstance(command, TyperGroup), f"collapsed into {type(command).__name__}"
    assert "check" in command.commands
