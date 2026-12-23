"""The table configuration contract.

One YAML file per table describes *what* to load and *how*; the ingestion framework
(Phase 4) only interprets this model. Every model is strict (unknown keys are errors, so
typos fail loudly) and immutable (a loaded config cannot be mutated by a job).

Cross-field rules encode lakehouse semantics, not just types. Each rule names the
mistake it prevents.
"""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StringConstraints, model_validator

# lowercase SQL identifier; a leading underscore is allowed for platform metadata columns
# such as _ingested_at
Identifier = Annotated[
    str, StringConstraints(pattern=r"^[a-z_][a-z0-9_]*$", min_length=1, max_length=63)
]
QualifiedTable = Annotated[str, StringConstraints(pattern=r"^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$")]

MAX_LOOKBACK = timedelta(days=30)

# Spark settings owned by the environment (spark-defaults.conf), not by a table.
_ENVIRONMENT_SPARK_PREFIXES = (
    "spark.master",
    "spark.sql.catalog.",
    "spark.sql.defaultCatalog",
    "spark.sql.extensions",
    "spark.jars",
    "spark.driver.",
    "spark.executor.",
)
# Table properties the framework derives itself; setting them by hand would contradict
# the `load` section.
_MANAGED_TABLE_PROPERTIES = (
    "format-version",
    "write.merge.mode",
    "write.update.mode",
    "write.delete.mode",
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


# ---------------------------------------------------------------- source


class JdbcOptions(_Strict):
    fetch_size: PositiveInt = 10_000
    # Parallel read: Spark splits [min, max] of a numeric column into num_partitions ranges.
    partition_column: Identifier | None = None
    num_partitions: int = Field(1, ge=1, le=64)

    @model_validator(mode="after")
    def _partitioning_is_complete(self) -> JdbcOptions:
        if (self.partition_column is None) != (self.num_partitions == 1):
            raise ValueError(
                "jdbc.partition_column and jdbc.num_partitions > 1 must be set together"
            )
        return self


class PostgresSource(_Strict):
    type: Literal["postgres"]
    connection: Identifier
    db_schema: Identifier = Field(alias="schema")
    table: Identifier
    # explicit projection; None = all columns (new source columns flow through)
    columns: tuple[Identifier, ...] | None = None
    jdbc: JdbcOptions = JdbcOptions()

    @property
    def qualified_name(self) -> str:
        return f"{self.db_schema}.{self.table}"


class IcebergSource(_Strict):
    """An existing lakehouse table (e.g. Bronze feeding Silver)."""

    type: Literal["iceberg"]
    table: QualifiedTable
    columns: tuple[Identifier, ...] | None = None


Source = Annotated[PostgresSource | IcebergSource, Field(discriminator="type")]


# ---------------------------------------------------------------- target

PartitionTransform = Literal["identity", "year", "month", "day", "hour", "bucket", "truncate"]


class PartitionField(_Strict):
    column: Identifier
    transform: PartitionTransform = "identity"
    width: PositiveInt | None = None  # bucket count or truncate width

    @model_validator(mode="after")
    def _width_only_where_meaningful(self) -> PartitionField:
        needs_width = self.transform in ("bucket", "truncate")
        if needs_width and self.width is None:
            raise ValueError(f"partition transform '{self.transform}' requires 'width'")
        if not needs_width and self.width is not None:
            raise ValueError(f"partition transform '{self.transform}' does not take 'width'")
        return self

    def to_sql(self) -> str:
        """Iceberg Spark DDL partition expression."""
        match self.transform:
            case "identity":
                return self.column
            case "bucket" | "truncate":
                return f"{self.transform}({self.width}, {self.column})"
            case _:  # year/month/day/hour -> years(col) ...
                return f"{self.transform}s({self.column})"


class Target(_Strict):
    namespace: Identifier
    table: Identifier
    # v2 only for now: PyIceberg (Maintenance Copilot) support for v3 lags (ADR-0004)
    format_version: Literal[2] = 2
    partition_by: tuple[PartitionField, ...] = ()
    properties: dict[str, str] = {}

    @model_validator(mode="after")
    def _no_managed_properties(self) -> Target:
        clashes = sorted(set(self.properties) & set(_MANAGED_TABLE_PROPERTIES))
        if clashes:
            raise ValueError(
                f"target.properties must not set {clashes}: they are derived from "
                "target.format_version and load.merge_mode"
            )
        columns = [p.column for p in self.partition_by]
        if len(columns) != len(set(columns)):
            raise ValueError("target.partition_by lists the same column twice")
        return self

    def qualified_name(self, catalog: str) -> str:
        return f"{catalog}.{self.namespace}.{self.table}"


# ---------------------------------------------------------------- load


class LoadStrategy(StrEnum):
    FULL = "full"  # replace the whole table each run
    APPEND = "append"  # add new/changed rows since the watermark
    MERGE = "merge"  # upsert by key since the watermark


class MergeMode(StrEnum):
    COPY_ON_WRITE = "copy-on-write"  # rewrite data files on update: fast reads
    MERGE_ON_READ = "merge-on-read"  # write delete files on update: fast writes


class Watermark(_Strict):
    column: Identifier
    # Re-read this much before the stored watermark: catches rows committed late with an
    # older timestamp (the source simulator produces exactly this). Accepts ISO 8601 ("PT48H").
    lookback: timedelta = timedelta(0)

    @model_validator(mode="after")
    def _lookback_bounds(self) -> Watermark:
        if not timedelta(0) <= self.lookback <= MAX_LOOKBACK:
            raise ValueError(f"watermark.lookback must be between 0 and {MAX_LOOKBACK}")
        return self


class Load(_Strict):
    strategy: LoadStrategy
    watermark: Watermark | None = None
    merge_mode: MergeMode | None = None
    # How to choose the surviving version when a batch contains several rows per key:
    # highest value wins, compared left to right (e.g. [updated_at, stat_id]).
    dedupe_order_by: tuple[Identifier, ...] = ()

    @model_validator(mode="after")
    def _strategy_rules(self) -> Load:
        if self.strategy is LoadStrategy.FULL:
            if self.watermark is not None:
                raise ValueError("strategy 'full' reloads everything: remove load.watermark")
        elif self.watermark is None:
            raise ValueError(
                f"strategy '{self.strategy}' is incremental: load.watermark is required"
            )

        if self.strategy is LoadStrategy.MERGE:
            if self.merge_mode is None:
                raise ValueError("strategy 'merge' requires load.merge_mode")
            if not self.dedupe_order_by:
                raise ValueError(
                    "strategy 'merge' requires load.dedupe_order_by: MERGE fails when the "
                    "batch holds several source rows for one target row"
                )
        elif self.merge_mode is not None:
            raise ValueError("load.merge_mode only applies to strategy 'merge'")
        return self


# ---------------------------------------------------------------- data quality


class _Rule(_Strict):
    severity: Literal["error", "warn"] = "error"


class NotNullRule(_Rule):
    type: Literal["not_null"]
    columns: tuple[Identifier, ...] = Field(min_length=1)


class UniqueRule(_Rule):
    type: Literal["unique"]
    columns: tuple[Identifier, ...] = Field(min_length=1)


class RangeRule(_Rule):
    type: Literal["range"]
    column: Identifier
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _bounds(self) -> RangeRule:
        if self.min is None and self.max is None:
            raise ValueError("range rule needs min and/or max")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("range rule has min > max")
        return self


class AcceptedValuesRule(_Rule):
    type: Literal["accepted_values"]
    column: Identifier
    values: tuple[str | int, ...] = Field(min_length=1)


class ExpressionRule(_Rule):
    """Row-level Spark SQL boolean expression that must hold, e.g. 'goals <= shots'."""

    type: Literal["expression"]
    name: Identifier
    expression: str = Field(min_length=1)


QualityRule = Annotated[
    NotNullRule | UniqueRule | RangeRule | AcceptedValuesRule | ExpressionRule,
    Field(discriminator="type"),
]


class Quality(_Strict):
    rules: tuple[QualityRule, ...] = ()
    # what happens to rows failing an `error` rule: stop the job, or divert them
    on_error: Literal["fail", "quarantine"] = "fail"


# ---------------------------------------------------------------- spark


class SparkOptions(_Strict):
    conf: dict[str, str] = {}

    @model_validator(mode="after")
    def _table_level_only(self) -> SparkOptions:
        for key in self.conf:
            if not key.startswith("spark."):
                raise ValueError(f"spark.conf key '{key}' must start with 'spark.'")
            if key.startswith(_ENVIRONMENT_SPARK_PREFIXES):
                raise ValueError(
                    f"spark.conf key '{key}' is environment-level (spark-defaults.conf / "
                    "submit options), not per table"
                )
        return self


# ---------------------------------------------------------------- table


class TableConfig(_Strict):
    name: Identifier
    description: str = ""
    source: Source
    target: Target
    keys: tuple[Identifier, ...] = ()  # business key of the target row
    load: Load
    spark: SparkOptions = SparkOptions()
    quality: Quality = Quality()

    @model_validator(mode="after")
    def _cross_section_rules(self) -> TableConfig:
        if len(self.keys) != len(set(self.keys)):
            raise ValueError("keys lists the same column twice")
        if self.load.strategy is LoadStrategy.MERGE and not self.keys:
            raise ValueError("strategy 'merge' requires keys (the MERGE ON condition)")
        watermark = self.load.watermark
        if (
            self.load.strategy is LoadStrategy.APPEND
            and watermark is not None
            and watermark.lookback > timedelta(0)
            and not self.keys
        ):
            raise ValueError(
                "append with watermark.lookback re-reads rows: keys are required so the "
                "overlap can be appended idempotently"
            )
        columns = self.source.columns
        if columns is not None:
            required = set(self.keys) | set(self.load.dedupe_order_by)
            if watermark is not None:
                required.add(watermark.column)
            missing = sorted(required - set(columns))
            if missing:
                raise ValueError(f"source.columns is missing columns used elsewhere: {missing}")
        return self
