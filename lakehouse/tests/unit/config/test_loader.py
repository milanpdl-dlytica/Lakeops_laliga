from __future__ import annotations

from pathlib import Path

import pytest

from lakehouseops.common.exceptions import ConfigError
from lakehouseops.config.loader import load_table_configs

REPO_CONF = Path(__file__).resolve().parents[4] / "conf" / "tables"

VALID = """
name: {name}
source: {{type: iceberg, table: bronze.src}}
target: {{namespace: silver, table: {table}}}
keys: [id]
load: {{strategy: full}}
"""


def write(directory: Path, filename: str, content: str) -> None:
    (directory / filename).write_text(content, encoding="utf-8")


def test_repository_table_configs_are_valid():
    """Guards CI: every committed config must satisfy the contract."""
    registry = load_table_configs(REPO_CONF)
    assert len(registry) == 6
    assert all(name.startswith("bronze_laliga_") for name in registry)


def test_loads_yaml_and_yml(tmp_path):
    write(tmp_path, "a.yaml", VALID.format(name="a", table="a"))
    write(tmp_path, "b.yml", VALID.format(name="b", table="b"))
    write(tmp_path, "notes.txt", "ignored")
    assert list(load_table_configs(tmp_path)) == ["a", "b"]


def test_reports_every_broken_file_at_once(tmp_path):
    write(tmp_path, "good.yaml", VALID.format(name="good", table="good"))
    write(tmp_path, "typo.yaml", VALID.format(name="typo", table="typo") + "extra_key: 1\n")
    write(tmp_path, "syntax.yaml", "name: [unclosed\n")
    with pytest.raises(ConfigError) as exc:
        load_table_configs(tmp_path)
    message = str(exc.value)
    assert message.startswith("2 invalid table config(s)")
    assert "typo.yaml: extra_key: Extra inputs are not permitted" in message
    assert "syntax.yaml: invalid YAML" in message


def test_name_must_match_file_name(tmp_path):
    write(tmp_path, "file_a.yaml", VALID.format(name="other", table="t"))
    with pytest.raises(ConfigError, match="must match the file name"):
        load_table_configs(tmp_path)


def test_two_configs_cannot_write_the_same_target(tmp_path):
    write(tmp_path, "a.yaml", VALID.format(name="a", table="same"))
    write(tmp_path, "b.yaml", VALID.format(name="b", table="same"))
    with pytest.raises(ConfigError, match=r"target silver.same is already written by 'a'"):
        load_table_configs(tmp_path)


def test_top_level_must_be_a_mapping(tmp_path):
    write(tmp_path, "a.yaml", "- just\n- a list\n")
    with pytest.raises(ConfigError, match="must be a mapping"):
        load_table_configs(tmp_path)


def test_yaml_tags_cannot_construct_python_objects(tmp_path):
    write(tmp_path, "a.yaml", "name: !!python/object/apply:os.system ['echo pwned']\n")
    with pytest.raises(ConfigError, match="invalid YAML"):
        load_table_configs(tmp_path)


def test_missing_or_empty_directory(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_table_configs(tmp_path / "nope")
    with pytest.raises(ConfigError, match="no table configs"):
        load_table_configs(tmp_path)


def test_registry_lookup_lists_known_tables(tmp_path):
    write(tmp_path, "a.yaml", VALID.format(name="a", table="a"))
    registry = load_table_configs(tmp_path)
    with pytest.raises(ConfigError, match="unknown table 'zzz'; configured tables: a"):
        registry["zzz"]
