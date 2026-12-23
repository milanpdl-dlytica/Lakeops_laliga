"""End-to-end lifecycle against a throwaway PostgreSQL 17 (same major as Supabase).

One module-scoped database is walked through: migrate -> seed -> 3 weeks -> evolution -> week.
Tests are ordered and build on each other on purpose: they describe the lifecycle.
"""

from __future__ import annotations

import psycopg
import pytest

from laliga_simulator import migrator
from laliga_simulator.exceptions import AlreadySeededError, MigrationChecksumError
from laliga_simulator.seeding import seed_source
from laliga_simulator.settings import SimulatorSettings
from laliga_simulator.simulation import WeeklySimulator

pytestmark = pytest.mark.integration

testcontainers_postgres = pytest.importorskip("testcontainers.postgres")


@pytest.fixture(scope="module")
def database_url():
    try:
        container = testcontainers_postgres.PostgresContainer("postgres:17-alpine", driver=None)
        container.start()
    except Exception as exc:  # docker not running / not installed
        pytest.skip(f"docker unavailable: {exc}")
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


@pytest.fixture(scope="module")
def settings(database_url):
    # high rates so every scenario is guaranteed to show up in 3 weeks
    return SimulatorSettings(
        database_url=database_url,
        _env_file=None,
        duplicate_rate=0.1,
        late_match_rate=0.3,
        postponement_rate=0.1,
    )


@pytest.fixture(scope="module")
def conn(database_url):
    with psycopg.connect(database_url, autocommit=True) as connection:
        yield connection


def _scalar(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()[0]


def test_migrate_is_idempotent(conn):
    assert migrator.apply(conn, migrator.discover(migrator.MIGRATIONS_DIR)) == ["V001"]
    assert migrator.apply(conn, migrator.discover(migrator.MIGRATIONS_DIR)) == []


def test_modified_migration_is_rejected(conn):
    original = migrator.discover(migrator.MIGRATIONS_DIR)[0]
    tampered = migrator.Migration(original.version, original.name, original.sql + "\n-- edit")
    with pytest.raises(MigrationChecksumError):
        migrator.apply(conn, [tampered])


def test_seed_creates_reference_data_once(conn, settings):
    report = seed_source(conn, settings)
    assert (report.teams, report.players, report.fixtures) == (20, 500, 380)
    assert _scalar(conn, "select count(*) from laliga.matches where status = 'scheduled'") == 380
    with pytest.raises(AlreadySeededError):
        seed_source(conn, settings)


def test_three_weeks_produce_every_scenario(conn, settings):
    simulator = WeeklySimulator(conn, settings)
    reports = [simulator.run_next_week() for _ in range(3)]
    assert [r.matchweek for r in reports] == [1, 2, 3]

    total = {
        key: sum(getattr(r, key) for r in reports)
        for key in ("duplicate_stats_rows", "duplicate_eod_rows", "late_stats_rows",
                    "stat_corrections", "assist_corrections", "market_value_updates")
    }  # fmt: skip
    assert all(v > 0 for v in total.values()), total
    assert sum(r.matches_postponed for r in reports) > 0

    # duplicates: natural key repeats
    dupes = _scalar(
        conn,
        "select count(*) from (select 1 from laliga.player_match_stats "
        "group by match_id, player_id having count(*) > 1) d",
    )
    assert dupes > 0

    # corrections: rows updated after being created
    assert _scalar(conn, "select count(*) from laliga.player_match_stats "
                         "where updated_at > created_at") > 0  # fmt: skip


def test_late_rows_reproduce_the_watermark_trap(conn):
    """Some rows were inserted AFTER other rows (higher stat_id) but carry an OLDER
    updated_at. An ingestion that saved max(updated_at) in between would never see them."""
    trapped = _scalar(
        conn,
        """
        select count(*) from laliga.player_match_stats s
        where s.updated_at < (
            select max(p.updated_at) from laliga.player_match_stats p
            where p.stat_id < s.stat_id
        )
        and s.updated_at = s.created_at  -- not a later correction
        """,
    )
    assert trapped > 0


def test_deduplicated_stats_reconcile_with_scores(conn):
    """Silver-style dedup (latest row per key) must reproduce every final score."""
    mismatches = _scalar(
        conn,
        """
        with latest as (
            select distinct on (match_id, player_id) match_id, team_id, goals
            from laliga.player_match_stats
            order by match_id, player_id, updated_at desc, stat_id desc
        ),
        team_goals as (
            select match_id, team_id, sum(goals) as goals from latest group by 1, 2
        )
        select count(*) from laliga.matches m
        where m.status = 'finished'
          and exists (select 1 from latest l where l.match_id = m.match_id)
          and (coalesce((select goals from team_goals t
                         where t.match_id = m.match_id and t.team_id = m.home_team_id), 0)
                 <> m.home_score
            or coalesce((select goals from team_goals t
                         where t.match_id = m.match_id and t.team_id = m.away_team_id), 0)
                 <> m.away_score)
        """,
    )
    assert mismatches == 0


def test_assists_reconcile_with_events_after_corrections(conn):
    mismatches = _scalar(
        conn,
        """
        with latest as (
            select distinct on (match_id, player_id) match_id, player_id, assists
            from laliga.player_match_stats
            order by match_id, player_id, stat_id desc
        ),
        event_assists as (
            select match_id, related_player_id as player_id, count(*) as assists
            from laliga.match_events
            where event_type = 'goal' and related_player_id is not null
            group by 1, 2
        )
        select count(*) from latest l
        left join event_assists e using (match_id, player_id)
        where l.assists <> coalesce(e.assists, 0)
        """,
    )
    assert mismatches == 0


def test_eod_has_one_logical_row_per_player_per_day(conn):
    assert _scalar(conn, "select count(distinct (snapshot_date, player_id)) "
                         "from laliga.player_eod") == 3 * 7 * 500  # fmt: skip


def test_schema_evolution_adds_expected_goals_for_new_rows_only(conn, settings):
    assert migrator.apply(conn, migrator.discover(migrator.EVOLUTIONS_DIR)) == ["E001"]
    report = WeeklySimulator(conn, settings).run_next_week()
    assert report.expected_goals_enabled
    week4_non_null = _scalar(
        conn,
        "select count(*) from laliga.player_match_stats s join laliga.matches m using (match_id) "
        "where m.matchweek = 4 and s.expected_goals is not null",
    )
    week1_non_null = _scalar(
        conn,
        "select count(*) from laliga.player_match_stats s join laliga.matches m using (match_id) "
        "where m.matchweek = 1 and s.expected_goals is not null and s.created_at = s.updated_at "
        "and s.created_at < (select min(applied_at) from laliga_meta.schema_migrations "
        "where version = 'E001')",
    )
    assert week4_non_null > 0
    assert week1_non_null == 0
