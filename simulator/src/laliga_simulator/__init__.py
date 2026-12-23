"""Mock La Liga source system for LakehouseOps.

Layers inside this package (dependencies point downwards only):

    cli            -> command-line entrypoint (typer)
    seeding,
    simulation     -> use-cases: orchestrate one seed / one simulated week in a transaction
    repository     -> all SQL against the ``laliga`` schema
    match_engine,
    squad,
    schedule       -> pure, deterministic generators (no I/O, unit-tested)
    reference      -> static reference data (clubs)
    settings, db, migrator, exceptions, logging_config -> infrastructure
"""

SOURCE_SCHEMA = "laliga"
META_SCHEMA = "laliga_meta"
