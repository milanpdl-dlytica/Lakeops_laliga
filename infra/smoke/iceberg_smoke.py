"""Lakehouse smoke test / compatibility spike.

Proves, end to end, that Spark + Iceberg + Lakekeeper (REST catalog) + RustFS work together
with the exact versions in the Spark image. Run it after any version or config change:

    docker compose -f infra/compose/compose.yaml run --rm spark-client \
        /opt/lakehouse/smoke/iceberg_smoke.py

Exits non-zero on the first failed check. Leaves the `smoke` tables in place so they can be
inspected in the Lakekeeper UI and RustFS console; each run recreates them.
"""

# Table names below are module constants, never external input -> S608 does not apply.
# ruff: noqa: S608

from __future__ import annotations

import sys
import time

from pyspark.sql import SparkSession

CATALOG = "lakehouse"
NAMESPACE = f"{CATALOG}.smoke"
EXPECTED_PYTHON = (3, 12)


class SmokeTestError(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeTestError(message)
    print(f"  ok  {message}")


def scalar(spark: SparkSession, sql: str):
    return spark.sql(sql).collect()[0][0]


def python_versions(spark: SparkSession) -> tuple[tuple[int, int], set[tuple[int, int]]]:
    driver = sys.version_info[:2]
    executors = set(
        spark.sparkContext.parallelize(range(8), 4)
        .map(lambda _: tuple(__import__("sys").version_info[:2]))
        .collect()
    )
    return driver, executors


def write_strategy(spark: SparkSession, table: str, mode: str) -> None:
    """Create a v2 table with the given MERGE mode, load it, MERGE into it, verify."""
    fq = f"{NAMESPACE}.{table}"
    spark.sql(f"DROP TABLE IF EXISTS {fq} PURGE")
    spark.sql(
        f"""
        CREATE TABLE {fq} (player_id BIGINT, name STRING, goals INT, matchweek INT)
        USING iceberg
        PARTITIONED BY (matchweek)
        TBLPROPERTIES (
            'format-version'    = '2',
            'write.merge.mode'  = '{mode}',
            'write.update.mode' = '{mode}',
            'write.delete.mode' = '{mode}'
        )
        """
    )
    spark.sql(
        f"INSERT INTO {fq} VALUES (1,'A',1,1), (2,'B',0,1), (3,'C',2,1), (4,'D',0,2), (5,'E',1,2)"
    )
    first_snapshot = scalar(
        spark, f"SELECT snapshot_id FROM {fq}.snapshots ORDER BY committed_at LIMIT 1"
    )

    spark.createDataFrame(
        [(2, "B", 3, 1), (6, "F", 1, 2)], "player_id BIGINT, name STRING, goals INT, matchweek INT"
    ).createOrReplaceTempView("updates")
    spark.sql(
        f"""
        MERGE INTO {fq} t USING updates u ON t.player_id = u.player_id
        WHEN MATCHED THEN UPDATE SET goals = u.goals
        WHEN NOT MATCHED THEN INSERT *
        """
    )

    check(
        scalar(spark, f"SELECT count(*) FROM {fq}") == 6,
        f"[{mode}] MERGE upserted 1 + inserted 1 row",
    )
    check(
        scalar(spark, f"SELECT goals FROM {fq} WHERE player_id = 2") == 3,
        f"[{mode}] update visible",
    )
    check(
        scalar(spark, f"SELECT count(*) FROM {fq} VERSION AS OF {first_snapshot}") == 5,
        f"[{mode}] time travel to first snapshot returns 5 rows",
    )
    delete_files = scalar(spark, f"SELECT count(*) FROM {fq}.delete_files")
    if mode == "merge-on-read":
        check(delete_files > 0, f"[{mode}] update wrote {delete_files} delete file(s)")
    else:
        check(delete_files == 0, f"[{mode}] update rewrote data files, no delete files")
    snapshots = scalar(spark, f"SELECT count(*) FROM {fq}.snapshots")
    check(snapshots == 2, f"[{mode}] 2 snapshots (insert, merge)")


def main() -> int:
    started = time.monotonic()
    spark = SparkSession.builder.appName("lakehouse-smoke").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    try:
        print(f"Spark {spark.version}")
        driver, executors = python_versions(spark)
        check(driver == EXPECTED_PYTHON, f"driver Python {driver}")
        check(executors == {EXPECTED_PYTHON}, f"executor Python {executors}")
        # a Scala Map via py4j: .size(), not len(); the driver's block manager counts too
        executors_up = spark.sparkContext._jsc.sc().getExecutorMemoryStatus().size() - 1
        print(f"  ..  {executors_up} executor(s) registered")

        spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {NAMESPACE}")
        check(
            "smoke" in [r[0] for r in spark.sql(f"SHOW NAMESPACES IN {CATALOG}").collect()],
            "namespace created via REST catalog",
        )

        write_strategy(spark, "players_cow", "copy-on-write")
        write_strategy(spark, "players_mor", "merge-on-read")

        # Fully qualified on purpose: 'smoke.players_mor' makes Spark first try a catalog
        # named 'smoke' (logs CatalogNotFoundException), then fall back to a namespace.
        result = spark.sql(
            f"CALL {CATALOG}.system.rewrite_data_files(table => '{NAMESPACE}.players_mor')"
        ).collect()[0]
        check(result is not None, "maintenance procedure rewrite_data_files runs")

        files = spark.sql(f"SELECT file_path FROM {NAMESPACE}.players_cow.files").collect()
        check(
            all(f.file_path.startswith("s3://lakehouse/warehouse/") for f in files),
            f"data files are in RustFS bucket ({files[0].file_path.split('/data/')[0]}/...)",
        )
    except SmokeTestError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    finally:
        spark.stop()
    print(f"SMOKE TEST PASSED in {time.monotonic() - started:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
