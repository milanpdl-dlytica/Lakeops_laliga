"""Load and validate every table config in a directory.

All files are validated and *all* problems are reported together, each prefixed with
its file, so one CI run shows every broken config instead of the first one.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path

import yaml
from pydantic import ValidationError

from lakehouseops.common.exceptions import ConfigError
from lakehouseops.config.models import TableConfig

_SUFFIXES = {".yaml", ".yml"}


class TableRegistry(Mapping[str, TableConfig]):
    """Read-only name -> TableConfig mapping with helpful lookups."""

    def __init__(self, configs: Mapping[str, TableConfig]) -> None:
        self._configs = dict(sorted(configs.items()))

    def __getitem__(self, name: str) -> TableConfig:
        try:
            return self._configs[name]
        except KeyError:
            raise ConfigError(
                f"unknown table '{name}'; configured tables: {', '.join(self._configs) or '-'}"
            ) from None

    def __iter__(self) -> Iterator[str]:
        return iter(self._configs)

    def __len__(self) -> int:
        return len(self._configs)


def _format_validation_error(path: Path, exc: ValidationError) -> list[str]:
    lines = []
    for err in exc.errors():
        location = ".".join(str(part) for part in err["loc"]) or "<root>"
        lines.append(f"{path.name}: {location}: {err['msg']}")
    return lines


def _parse_file(path: Path) -> TableConfig:
    try:
        # safe_load: YAML tags cannot instantiate arbitrary Python objects
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path.name}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path.name}: top level must be a mapping")
    try:
        config = TableConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError("\n".join(_format_validation_error(path, exc))) from exc
    if config.name != path.stem:
        raise ConfigError(f"{path.name}: name '{config.name}' must match the file name")
    return config


def load_table_configs(directory: Path) -> TableRegistry:
    if not directory.is_dir():
        raise ConfigError(f"table config directory not found: {directory}")
    files = sorted(p for p in directory.iterdir() if p.suffix in _SUFFIXES)
    if not files:
        raise ConfigError(f"no table configs (*.yaml) in {directory}")

    configs: dict[str, TableConfig] = {}
    errors: list[str] = []
    targets: dict[str, str] = {}
    for path in files:
        try:
            config = _parse_file(path)
        except ConfigError as exc:
            errors.append(str(exc))
            continue
        if config.name in configs:
            errors.append(f"{path.name}: duplicate table name '{config.name}'")
            continue
        target = f"{config.target.namespace}.{config.target.table}"
        if target in targets:
            errors.append(f"{path.name}: target {target} is already written by '{targets[target]}'")
            continue
        targets[target] = config.name
        configs[config.name] = config

    if errors:
        raise ConfigError(f"{len(errors)} invalid table config(s):\n" + "\n".join(errors))
    return TableRegistry(configs)
