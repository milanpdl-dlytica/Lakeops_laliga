"""Use-case: simulate the next matchweek as ONE atomic transaction.

Order of operations within a week (each step is a source-data scenario):

1. Late stats      - finished matches from earlier runs that still have no stats get them now
                     (optionally backdated -> watermark trap).
2. Postponed games - games postponed >= 2 matchweeks ago are played (late-arriving facts).
3. This week       - scheduled games are played or postponed; events are written for every
                     played game, stats for all except the ones whose feed is "late".
4. Corrections     - stat-line revisions and assist reassignments on earlier weeks.
5. Duplicates      - a sample of this week's stats rows is resent by the feed.
6. Players         - market values move (slowly changing dimension).
7. EOD snapshots   - one season-to-date row per player per day (Tue..Mon), some resent.

Randomness is derived from (seed, season, matchweek) or (seed, match_id), so a given week
always produces the same data, and a match's stats can be regenerated identically when
they arrive late.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

import psycopg
import structlog

from laliga_simulator.db import acquire_lock
from laliga_simulator.exceptions import NotSeededError, SeasonCompleteError
from laliga_simulator.match_engine import MatchResult, SquadPlayer, TeamSide, simulate_match
from laliga_simulator.reference import CLUBS_BY_ID
from laliga_simulator.repository import EodRow, FixtureRow, SourceRepository
from laliga_simulator.schedule import MADRID, matchweek_friday, snapshot_window
from laliga_simulator.settings import SimulatorSettings

log = structlog.get_logger(__name__)

_FITNESS = (("fit", 0.90), ("doubtful", 0.06), ("injured", 0.04))


@dataclass
class WeekReport:
    matchweek: int
    matches_played: int = 0
    matches_postponed: int = 0
    postponed_matches_played: int = 0
    events: int = 0
    stats_rows: int = 0
    stats_deferred_matches: int = 0
    late_stats_matches: int = 0
    late_stats_rows: int = 0
    stat_corrections: int = 0
    assist_corrections: int = 0
    duplicate_stats_rows: int = 0
    eod_rows: int = 0
    duplicate_eod_rows: int = 0
    market_value_updates: int = 0
    expected_goals_enabled: bool = False


class WeeklySimulator:
    def __init__(
        self,
        conn: psycopg.Connection,
        settings: SimulatorSettings,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._conn = conn
        self._settings = settings
        self._repo = SourceRepository(conn)
        self._clock = clock
        self._squads: dict[int, list[SquadPlayer]] = {}
        self._capacities: dict[int, int] = {}

    # ------------------------------------------------------------------ public API
    def run_next_week(self) -> WeekReport:
        with self._conn.transaction():
            acquire_lock(self._conn)
            self._repo.ensure_migrated()
            if not self._repo.is_seeded():
                raise NotSeededError("source is empty - run `laliga-sim seed` first")
            week = self._repo.next_matchweek(self._settings.season)
            if week is None:
                raise SeasonCompleteError(f"season {self._settings.season} is fully simulated")

            report = WeekReport(
                matchweek=week,
                expected_goals_enabled=self._repo.has_column(
                    "player_match_stats", "expected_goals"
                ),
            )
            rng = random.Random(f"{self._settings.seed}:week:{self._settings.season}:{week}")
            self._squads = self._repo.load_squads()
            self._capacities = self._repo.stadium_capacities()

            self._deliver_late_stats(report)
            played = self._play_postponed(week, report)
            played += self._play_matchweek(week, rng, report)
            self._apply_corrections(week, rng, report)
            self._resend_stats(played, rng, report)
            self._move_market_values(rng, report)
            self._write_eod_snapshots(week, rng, report)

        log.info("matchweek_simulated", **report.__dict__)
        return report

    # ------------------------------------------------------------------ steps
    def _simulate(self, fixture: FixtureRow) -> MatchResult:
        rng = random.Random(f"{self._settings.seed}:match:{fixture.match_id}")
        home, away = fixture.home_team_id, fixture.away_team_id
        return simulate_match(
            TeamSide(home, CLUBS_BY_ID[home].strength, self._squads[home]),
            TeamSide(away, CLUBS_BY_ID[away].strength, self._squads[away]),
            self._capacities[home],
            rng,
        )

    def _write_stats(
        self,
        fixture: FixtureRow,
        result: MatchResult,
        report: WeekReport,
        written_at: datetime | None = None,
    ) -> None:
        self._repo.insert_stats(
            fixture.match_id,
            result.lines,
            with_expected_goals=report.expected_goals_enabled,
            written_at=written_at,
        )

    def _deliver_late_stats(self, report: WeekReport) -> None:
        for fixture in self._repo.finished_fixtures_without_stats(self._settings.season):
            result = self._simulate(fixture)
            written_at = fixture.updated_at if self._settings.backdate_late_rows else None
            self._write_stats(fixture, result, report, written_at)
            report.late_stats_matches += 1
            report.late_stats_rows += len(result.lines)

    def _play(self, fixture: FixtureRow, kickoff: datetime, report: WeekReport) -> MatchResult:
        result = self._simulate(fixture)
        self._repo.finish(fixture.match_id, result, kickoff)
        self._repo.insert_events(fixture.match_id, result.events)
        report.events += len(result.events)
        return result

    def _play_postponed(self, week: int, report: WeekReport) -> list[int]:
        """Postponed games are rescheduled to the Wednesday before this matchweek."""
        wednesday = matchweek_friday(self._settings.season_start, week) - timedelta(days=2)
        kickoff = datetime.combine(wednesday, time(21, 0), tzinfo=MADRID)
        played = []
        for fixture in self._repo.postponed_fixtures_due(self._settings.season, week):
            result = self._play(fixture, kickoff, report)
            self._write_stats(fixture, result, report)
            report.postponed_matches_played += 1
            report.stats_rows += len(result.lines)
            played.append(fixture.match_id)
        return played

    def _play_matchweek(self, week: int, rng: random.Random, report: WeekReport) -> list[int]:
        played = []
        for fixture in self._repo.scheduled_fixtures(self._settings.season, week):
            if rng.random() < self._settings.postponement_rate:
                self._repo.postpone(fixture.match_id)
                report.matches_postponed += 1
                continue
            result = self._play(fixture, fixture.kickoff_at, report)
            report.matches_played += 1
            if rng.random() < self._settings.late_match_rate:
                report.stats_deferred_matches += 1  # stats feed arrives next run
                continue
            self._write_stats(fixture, result, report)
            report.stats_rows += len(result.lines)
            played.append(fixture.match_id)
        return played

    def _apply_corrections(self, week: int, rng: random.Random, report: WeekReport) -> None:
        season = self._settings.season
        candidates = self._repo.latest_stat_rows_before(season, week)
        for stat_id, rating in rng.sample(
            candidates, min(self._settings.stat_corrections_per_week, len(candidates))
        ):
            revised = float(rating or 6.0) + rng.choice([-0.4, 0.3])
            new_rating = round(min(10.0, max(3.0, revised)), 1)
            self._repo.correct_stat_row(stat_id, new_rating)
            report.stat_corrections += 1

        goals = self._repo.assisted_goals_before(season, week)
        for event_id, match_id, team_id, old in rng.sample(
            goals, min(self._settings.assist_corrections_per_week, len(goals))
        ):
            scorer = self._repo.scorer_of(event_id)
            options = self._repo.assist_reassignment_candidates(match_id, team_id, [scorer, old])
            if not options:
                continue
            self._repo.reassign_assist(event_id, match_id, old, rng.choice(options))
            report.assist_corrections += 1

    def _resend_stats(self, match_ids: list[int], rng: random.Random, report: WeekReport) -> None:
        stat_ids = self._repo.stat_ids_for_matches(match_ids)
        resend = [s for s in stat_ids if rng.random() < self._settings.duplicate_rate]
        if resend:
            report.duplicate_stats_rows = self._repo.duplicate_stats(resend)

    def _move_market_values(self, rng: random.Random, report: WeekReport) -> None:
        players = self._repo.player_market_values()
        for player_id, value in rng.sample(
            players, min(self._settings.market_value_updates_per_week, len(players))
        ):
            new_value = int(value * rng.uniform(0.85, 1.15)) // 100_000 * 100_000
            self._repo.update_market_value(player_id, max(new_value, 100_000))
            report.market_value_updates += 1

    def _write_eod_snapshots(self, week: int, rng: random.Random, report: WeekReport) -> None:
        first, last = snapshot_window(self._settings.season_start, week)
        aggregates = self._repo.season_to_date_aggregates(self._settings.season, first, last)
        statuses, weights = zip(*_FITNESS, strict=True)
        rows = [
            EodRow(
                snapshot_date=snapshot_date,
                player_id=player_id,
                team_id=team_id,
                appearances=apps,
                minutes_played=minutes,
                goals=goals,
                assists=assists,
                chances_created=chances,
                yellow_cards=yellow,
                red_cards=red,
                avg_rating=avg_rating,
                market_value_eur=value,
                fitness_status=rng.choices(statuses, weights)[0],
            )
            for (snapshot_date, player_id, team_id, apps, minutes, goals, assists, chances,
                 yellow, red, avg_rating, value) in aggregates
        ]  # fmt: skip
        eod_ids = self._repo.insert_eod(rows)
        report.eod_rows = len(eod_ids)
        resend = [i for i in eod_ids if rng.random() < self._settings.duplicate_rate]
        if resend:
            report.duplicate_eod_rows = self._repo.duplicate_eod(resend)
