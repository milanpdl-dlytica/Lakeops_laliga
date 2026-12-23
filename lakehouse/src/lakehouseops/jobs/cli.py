"""Spark job dispatcher: `spark-submit .../spark_entrypoint.py <command> [options]`.

Jobs are thin: parse arguments, set up logging and context, call a service, map errors to
exit codes. Orchestrators (Airflow) only ever call this entrypoint, so Compose and
Kubernetes run identical code.
"""

from __future__ import annotations

import sys
import uuid
from typing import TYPE_CHECKING

import typer

import lakehouseops
from lakehouseops.common.exceptions import LakehouseError
from lakehouseops.common.log import bind_run_context, configure_logging, get_logger
from lakehouseops.common.settings import PlatformSettings
from lakehouseops.common.spark import build_spark_session
from lakehouseops.config.loader import load_table_configs

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

app = typer.Typer(no_args_is_help=True, add_completion=False)
log = get_logger(__name__)


@app.callback()
def _jobs() -> None:
    """LakehouseOps Spark jobs."""
    # An explicit callback keeps commands as subcommands even while only one exists.


def _executor_library_versions(spark: SparkSession) -> set[str]:
    def probe(_rows):
        import lakehouseops as lib  # imported on the executor, from its own venv

        yield lib.__version__

    return set(spark.sparkContext.parallelize(range(4), 4).mapPartitions(probe).collect())


@app.command()
def check() -> None:
    """Platform readiness: configs valid, catalog reachable, library identical on executors."""
    settings = PlatformSettings()
    configure_logging(settings.log_level, json_output=settings.log_json)
    bind_run_context(job="check", run_id=str(uuid.uuid4()), environment=settings.environment)
    try:
        registry = load_table_configs(settings.table_config_dir)
        log.info("table_configs_loaded", count=len(registry), tables=list(registry))

        spark = build_spark_session("lakehouse-check")
        try:
            namespaces = [
                r[0] for r in spark.sql(f"SHOW NAMESPACES IN {settings.catalog}").collect()
            ]
            log.info("catalog_reachable", catalog=settings.catalog, namespaces=namespaces)

            executor_versions = _executor_library_versions(spark)
            if executor_versions != {lakehouseops.__version__}:
                raise LakehouseError(
                    f"library version mismatch: driver {lakehouseops.__version__}, "
                    f"executors {sorted(executor_versions)}"
                )
            log.info(
                "library_consistent",
                version=lakehouseops.__version__,
                python=".".join(map(str, sys.version_info[:3])),
                spark=spark.version,
            )
        finally:
            spark.stop()
    except LakehouseError as exc:
        log.error("check_failed", error=str(exc))
        raise typer.Exit(code=1) from exc
    log.info("check_passed")


def main() -> None:
    app()
