"""Exception hierarchy. Jobs catch ``LakehouseError`` at the edge and exit non-zero.

New exception types are added when a phase needs them (source read, write, data quality,
watermark in Phase 4/5), not speculatively.
"""


class LakehouseError(Exception):
    """Base class for all platform errors."""


class ConfigError(LakehouseError):
    """Table configuration is missing, malformed or violates the contract."""


class ConnectionNotConfiguredError(LakehouseError):
    """A named connection has no (valid) environment variable."""
