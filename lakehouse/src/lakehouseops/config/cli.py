"""`lakehouse-config`: validate and inspect table configs (CI, pre-commit, humans)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from lakehouseops.common.exceptions import ConfigError
from lakehouseops.common.settings import PlatformSettings
from lakehouseops.config.loader import TableRegistry, load_table_configs

app = typer.Typer(no_args_is_help=True, help="Validate and inspect lakehouse table configs.")

DirOption = Annotated[
    Path | None,
    typer.Option("--dir", help="Config directory (default: LAKEHOUSE_TABLE_CONFIG_DIR)"),
]


def _load(directory: Path | None) -> TableRegistry:
    path = directory or PlatformSettings().table_config_dir
    try:
        return load_table_configs(path)
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def validate(directory: DirOption = None) -> None:
    """Validate all configs; exit 1 and list every problem if any is invalid."""
    registry = _load(directory)
    for name, cfg in registry.items():
        mode = f" ({cfg.load.merge_mode})" if cfg.load.merge_mode else ""
        typer.echo(
            f"  ok  {name:<34} {cfg.source.type:<8} -> "
            f"{cfg.target.namespace + '.' + cfg.target.table:<38} {cfg.load.strategy}{mode}"
        )
    typer.echo(f"{len(registry)} table config(s) valid")


@app.command()
def show(name: str, directory: DirOption = None) -> None:
    """Print one config with all defaults resolved."""
    registry = _load(directory)
    try:
        cfg = registry[name]
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(cfg.model_dump_json(indent=2, by_alias=True))
