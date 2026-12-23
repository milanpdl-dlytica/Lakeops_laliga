"""LakehouseOps platform library.

    config/   the table configuration contract (Pydantic) and its YAML loader
    common/   settings, connections, logging, exceptions, SparkSession factory
    jobs/     entrypoints invoked by spark-submit (thin: parse args, call services)

Nothing in ``config`` or ``common`` (except ``common.spark``) imports pyspark, so the
contract can be validated anywhere: CI, a laptop without Java, the Maintenance Copilot.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("lakehouseops")
except PackageNotFoundError:  # running from a source tree without installation
    __version__ = "0.0.0+unknown"
