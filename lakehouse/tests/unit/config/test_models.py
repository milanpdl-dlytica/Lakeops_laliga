"""The table contract: each test names the mistake a rule prevents."""

from __future__ import annotations

import copy
from datetime import timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from lakehouseops.config.models import (
    LoadStrategy,
    MergeMode,
    PartitionField,
    TableConfig,
)

BASE: dict[str, Any] = {
    "name": "silver_player_match_stats",
    "source": {"type": "iceberg", "table": "bronze.laliga_player_match_stats"},
    "target": {"namespace": "silver", "table": "player_match_stats"},
    "keys": ["match_id", "player_id"],
    "load": {
        "strategy": "merge",
        "merge_mode": "merge-on-read",
        "watermark": {"column": "updated_at", "lookback": "P7D"},
        "dedupe_order_by": ["updated_at", "stat_id"],
    },
}


def build(**overrides: Any) -> dict[str, Any]:
    """BASE with nested overrides, e.g. build(load={"strategy": "full"})."""
    data = copy.deepcopy(BASE)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            data[key] = {**data[key], **value}
        else:
            data[key] = value
    return data


def invalid(data: dict[str, Any], match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        TableConfig.model_validate(data)


# ---------------------------------------------------------------- happy path


def test_valid_merge_config_parses_with_typed_values():
    cfg = TableConfig.model_validate(BASE)
    assert cfg.load.strategy is LoadStrategy.MERGE
    assert cfg.load.merge_mode is MergeMode.MERGE_ON_READ
    assert cfg.load.watermark.lookback == timedelta(days=7)
    assert cfg.target.format_version == 2
    assert cfg.target.qualified_name("lakehouse") == "lakehouse.silver.player_match_stats"


def test_configs_are_immutable():
    cfg = TableConfig.model_validate(BASE)
    with pytest.raises(ValidationError):
        cfg.name = "other"  # type: ignore[misc]


def test_postgres_source_uses_schema_alias():
    cfg = TableConfig.model_validate(
        build(
            source={"type": "postgres", "connection": "src", "schema": "laliga", "table": "t"},
        )
    )
    assert cfg.source.qualified_name == "laliga.t"


# ---------------------------------------------------------------- strictness


def test_typo_in_key_is_rejected_not_ignored():
    invalid(build(load={"stratgy": "full"}), "Extra inputs are not permitted")


def test_identifiers_must_be_lowercase_sql_names():
    invalid(build(target={"namespace": "Silver", "table": "x"}), "should match pattern")
    invalid(build(keys=["match-id"]), "should match pattern")


def test_unknown_source_type_is_rejected():
    invalid(
        build(source={"type": "mysql", "table": "a.b"}), "does not match any of the expected tags"
    )


# ---------------------------------------------------------------- load strategy rules


def test_full_load_with_watermark_is_contradictory():
    invalid(
        build(load={"strategy": "full", "merge_mode": None, "dedupe_order_by": []}),
        "strategy 'full' reloads everything",
    )


@pytest.mark.parametrize("strategy", ["append", "merge"])
def test_incremental_strategies_need_a_watermark(strategy):
    invalid(build(load={"strategy": strategy, "watermark": None}), "is incremental")


def test_merge_without_merge_mode_is_rejected():
    invalid(build(load={"merge_mode": None}), "requires load.merge_mode")


def test_merge_mode_on_append_is_rejected():
    invalid(build(load={"strategy": "append"}), "only applies to strategy 'merge'")


def test_merge_needs_a_dedupe_order_otherwise_merge_fails_on_duplicates():
    invalid(build(load={"dedupe_order_by": []}), "requires load.dedupe_order_by")


def test_merge_needs_keys_for_the_on_condition():
    invalid(build(keys=[]), "requires keys")


def test_append_with_lookback_needs_keys_for_idempotent_overlap():
    data = build(keys=[], load={"strategy": "append", "merge_mode": None, "dedupe_order_by": []})
    invalid(data, "keys are required")


def test_append_without_lookback_may_omit_keys():
    data = build(
        keys=[],
        load={
            "strategy": "append",
            "merge_mode": None,
            "dedupe_order_by": [],
            "watermark": {"column": "updated_at"},
        },
    )
    assert TableConfig.model_validate(data).keys == ()


@pytest.mark.parametrize("lookback", ["-PT1H", "P31D"])
def test_lookback_is_bounded(lookback):
    invalid(build(load={"watermark": {"column": "updated_at", "lookback": lookback}}), "lookback")


def test_duplicate_keys_are_rejected():
    invalid(build(keys=["match_id", "match_id"]), "same column twice")


def test_projection_must_include_key_watermark_and_order_columns():
    data = build(
        source={"type": "iceberg", "table": "bronze.t", "columns": ["match_id", "goals"]},
    )
    invalid(data, r"missing columns used elsewhere: \['player_id', 'stat_id', 'updated_at'\]")


# ---------------------------------------------------------------- target rules


def test_managed_table_properties_cannot_be_overridden():
    invalid(
        build(target={"namespace": "s", "table": "t", "properties": {"write.merge.mode": "x"}}),
        "derived from",
    )


def test_only_format_version_2_for_now():
    invalid(
        build(target={"namespace": "s", "table": "t", "format_version": 3}), "Input should be 2"
    )


@pytest.mark.parametrize(
    ("field", "sql"),
    [
        ({"column": "season"}, "season"),
        ({"column": "_ingested_at", "transform": "day"}, "days(_ingested_at)"),
        ({"column": "kickoff_at", "transform": "month"}, "months(kickoff_at)"),
        ({"column": "player_id", "transform": "bucket", "width": 16}, "bucket(16, player_id)"),
        ({"column": "name", "transform": "truncate", "width": 3}, "truncate(3, name)"),
    ],
)
def test_partition_fields_render_iceberg_ddl(field, sql):
    assert PartitionField.model_validate(field).to_sql() == sql


def test_bucket_without_width_is_rejected():
    with pytest.raises(ValidationError, match="requires 'width'"):
        PartitionField.model_validate({"column": "c", "transform": "bucket"})


def test_width_on_day_transform_is_rejected():
    with pytest.raises(ValidationError, match="does not take 'width'"):
        PartitionField.model_validate({"column": "c", "transform": "day", "width": 2})


def test_partition_column_listed_twice_is_rejected():
    target = {"namespace": "s", "table": "t", "partition_by": [{"column": "a"}, {"column": "a"}]}
    invalid(build(target=target), "same column twice")


# ---------------------------------------------------------------- jdbc / spark / quality


def test_jdbc_partitioning_must_be_complete():
    source = {
        "type": "postgres",
        "connection": "c",
        "schema": "s",
        "table": "t",
        "jdbc": {"partition_column": "id"},
    }
    invalid(build(source=source), "must be set together")


@pytest.mark.parametrize(
    ("key", "match"),
    [
        ("shuffle.partitions", "must start with 'spark.'"),
        ("spark.sql.catalog.lakehouse.uri", "environment-level"),
        ("spark.executor.memory", "environment-level"),
    ],
)
def test_tables_cannot_override_environment_spark_settings(key, match):
    invalid(build(spark={"conf": {key: "x"}}), match)


def test_table_level_spark_tuning_is_allowed():
    cfg = TableConfig.model_validate(build(spark={"conf": {"spark.sql.shuffle.partitions": "4"}}))
    assert cfg.spark.conf == {"spark.sql.shuffle.partitions": "4"}


def test_quality_rules_are_parsed_by_type():
    rules = [
        {"type": "not_null", "columns": ["match_id"]},
        {"type": "range", "column": "goals", "min": 0, "max": 10, "severity": "warn"},
        {"type": "accepted_values", "column": "position", "values": ["GK", "DEF"]},
        {"type": "expression", "name": "goals_le_shots", "expression": "goals <= shots"},
        {"type": "unique", "columns": ["match_id", "player_id"]},
    ]
    cfg = TableConfig.model_validate(build(quality={"rules": rules, "on_error": "quarantine"}))
    assert [type(r).__name__ for r in cfg.quality.rules] == [
        "NotNullRule",
        "RangeRule",
        "AcceptedValuesRule",
        "ExpressionRule",
        "UniqueRule",
    ]


@pytest.mark.parametrize(
    ("rule", "match"),
    [
        ({"type": "range", "column": "g"}, "needs min and/or max"),
        ({"type": "range", "column": "g", "min": 5, "max": 1}, "min > max"),
        ({"type": "not_null", "columns": []}, "at least 1 item"),
        ({"type": "accepted_values", "column": "p", "values": []}, "at least 1 item"),
    ],
)
def test_invalid_quality_rules(rule, match):
    invalid(build(quality={"rules": [rule]}), match)
