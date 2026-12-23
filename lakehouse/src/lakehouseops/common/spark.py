"""SparkSession factory.

Cluster-level settings (master, catalog, extensions, remote signing) come from the
environment's ``spark-defaults.conf``. Jobs add only table-level tuning (e.g. shuffle
partitions) from the table config; ``config.models.SparkOptions`` forbids overriding
environment-level keys.

pyspark is imported lazily so the rest of the library works without Spark installed.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import SparkSession


def build_spark_session(app_name: str, conf: Mapping[str, str] | None = None) -> SparkSession:
    from pyspark.sql import SparkSession

    builder = SparkSession.builder.appName(app_name)
    for key, value in (conf or {}).items():
        builder = builder.config(key, value)
    return builder.getOrCreate()
