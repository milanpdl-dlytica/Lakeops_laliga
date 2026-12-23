"""Domain exceptions. The CLI maps these to clear messages and non-zero exit codes."""


class SimulatorError(Exception):
    """Base class for all simulator errors."""


class SchemaNotMigratedError(SimulatorError):
    """The laliga schema does not exist yet; run `laliga-sim migrate`."""


class NotSeededError(SimulatorError):
    """Reference data (teams, players, fixtures) has not been seeded yet."""


class AlreadySeededError(SimulatorError):
    """Seeding was requested but the source already contains reference data."""


class SeasonCompleteError(SimulatorError):
    """All 38 matchweeks have already been simulated."""


class MigrationChecksumError(SimulatorError):
    """An already-applied migration file was modified after it was applied."""
