"""All SQL against the ``laliga`` source schema lives here (Repository pattern).

Use-cases (seeding, simulation) call these methods inside a transaction they own;
the repository never commits on its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

import psycopg

from laliga_simulator.exceptions import SchemaNotMigratedError, SimulatorError
from laliga_simulator.match_engine import MatchEvent, MatchResult, PlayerLine, SquadPlayer
from laliga_simulator.reference import Club
from laliga_simulator.squad import NewPlayer

_STAT_COLUMNS = (
    "match_id, player_id, team_id, is_starter, minutes_played, goals, assists, shots, "
    "shots_on_target, chances_created, passes_attempted, passes_completed, tackles, "
    "yellow_cards, red_cards, rating"
)
_EOD_COLUMNS = (
    "snapshot_date, player_id, team_id, appearances, minutes_played, goals, assists, "
    "chances_created, yellow_cards, red_cards, avg_rating, market_value_eur, fitness_status"
)


@dataclass(frozen=True)
class FixtureRow:
    match_id: int
    matchweek: int
    home_team_id: int
    away_team_id: int
    kickoff_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class NewFixture:
    season: str
    matchweek: int
    kickoff_at: datetime
    home_team_id: int
    away_team_id: int
    venue: str
    referee: str


@dataclass(frozen=True)
class EodRow:
    snapshot_date: date
    player_id: int
    team_id: int
    appearances: int
    minutes_played: int
    goals: int
    assists: int
    chances_created: int
    yellow_cards: int
    red_cards: int
    avg_rating: float | None
    market_value_eur: int
    fitness_status: str


class SourceRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    # ------------------------------------------------------------------ state checks
    def ensure_migrated(self) -> None:
        row = self._conn.execute("select to_regclass('laliga.player_match_stats')").fetchone()
        if row is None or row[0] is None:
            raise SchemaNotMigratedError("schema 'laliga' not found - run `laliga-sim migrate`")

    def is_seeded(self) -> bool:
        row = self._conn.execute("select exists (select 1 from laliga.teams)").fetchone()
        return bool(row and row[0])

    def has_column(self, table: str, column: str) -> bool:
        row = self._conn.execute(
            "select exists (select 1 from information_schema.columns "
            "where table_schema = 'laliga' and table_name = %s and column_name = %s)",
            (table, column),
        ).fetchone()
        return bool(row and row[0])

    def table_counts(self) -> dict[str, int]:
        tables = ["teams", "players", "matches", "match_events", "player_match_stats", "player_eod"]
        query = " union all ".join(
            f"select '{t}', count(*) from laliga.{t}"  # noqa: S608 - fixed table list
            for t in tables
        )
        return {name: count for name, count in self._conn.execute(query).fetchall()}

    # ------------------------------------------------------------------ seeding
    def insert_teams(self, clubs: Iterable[Club]) -> None:
        with self._conn.cursor() as cur:
            cur.executemany(
                "insert into laliga.teams (team_id, team_name, short_name, city, stadium, "
                "stadium_capacity, founded_year) values (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (c.team_id, c.team_name, c.short_name, c.city, c.stadium,
                     c.stadium_capacity, c.founded_year)
                    for c in clubs
                ],
            )  # fmt: skip

    def insert_players(self, players: Iterable[NewPlayer]) -> None:
        with self._conn.cursor() as cur:
            cur.executemany(
                "insert into laliga.players (team_id, full_name, position, nationality, "
                "date_of_birth, shirt_number, preferred_foot, height_cm, market_value_eur, "
                "contract_until) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (p.team_id, p.full_name, p.position, p.nationality, p.date_of_birth,
                     p.shirt_number, p.preferred_foot, p.height_cm, p.market_value_eur,
                     p.contract_until)
                    for p in players
                ],
            )  # fmt: skip

    def insert_fixtures(self, fixtures: Iterable[NewFixture]) -> None:
        with self._conn.cursor() as cur:
            cur.executemany(
                "insert into laliga.matches (season, matchweek, kickoff_at, home_team_id, "
                "away_team_id, venue, referee) values (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (f.season, f.matchweek, f.kickoff_at, f.home_team_id, f.away_team_id,
                     f.venue, f.referee)
                    for f in fixtures
                ],
            )  # fmt: skip

    # ------------------------------------------------------------------ reads for simulation
    def load_squads(self) -> dict[int, list[SquadPlayer]]:
        squads: dict[int, list[SquadPlayer]] = {}
        rows = self._conn.execute(
            "select player_id, team_id, position from laliga.players order by player_id"
        ).fetchall()
        for player_id, team_id, position in rows:
            squads.setdefault(team_id, []).append(SquadPlayer(player_id, team_id, position))
        return squads

    def stadium_capacities(self) -> dict[int, int]:
        rows = self._conn.execute("select team_id, stadium_capacity from laliga.teams").fetchall()
        return dict(rows)

    def next_matchweek(self, season: str) -> int | None:
        row = self._conn.execute(
            "select min(matchweek) from laliga.matches where season = %s and status = 'scheduled'",
            (season,),
        ).fetchone()
        return row[0] if row else None

    def _fixtures(self, where: str, params: Sequence[object]) -> list[FixtureRow]:
        rows = self._conn.execute(
            "select match_id, matchweek, home_team_id, away_team_id, kickoff_at, updated_at "  # noqa: S608
            f"from laliga.matches m where {where} order by kickoff_at, match_id",
            params,
        ).fetchall()
        return [FixtureRow(*row) for row in rows]

    def scheduled_fixtures(self, season: str, matchweek: int) -> list[FixtureRow]:
        return self._fixtures("season = %s and matchweek = %s and status = 'scheduled'",
                              (season, matchweek))  # fmt: skip

    def postponed_fixtures_due(self, season: str, matchweek: int) -> list[FixtureRow]:
        """Postponed games are replayed two matchweeks later."""
        return self._fixtures("season = %s and status = 'postponed' and matchweek <= %s",
                              (season, matchweek - 2))  # fmt: skip

    def finished_fixtures_without_stats(self, season: str) -> list[FixtureRow]:
        return self._fixtures(
            "season = %s and status = 'finished' and not exists "
            "(select 1 from laliga.player_match_stats s where s.match_id = m.match_id)",
            (season,),
        )

    # ------------------------------------------------------------------ match writes
    def postpone(self, match_id: int) -> None:
        self._conn.execute(
            "update laliga.matches set status = 'postponed' where match_id = %s", (match_id,)
        )

    def finish(self, match_id: int, result: MatchResult, kickoff_at: datetime) -> None:
        self._conn.execute(
            "update laliga.matches set status = 'finished', home_score = %s, away_score = %s, "
            "attendance = %s, kickoff_at = %s where match_id = %s",
            (result.home_score, result.away_score, result.attendance, kickoff_at, match_id),
        )

    def insert_events(self, match_id: int, events: Sequence[MatchEvent]) -> None:
        with self._conn.cursor() as cur:
            cur.executemany(
                "insert into laliga.match_events (match_id, minute, event_type, team_id, "
                "player_id, related_player_id) values (%s, %s, %s, %s, %s, %s)",
                [
                    (match_id, e.minute, e.event_type, e.team_id, e.player_id,
                     e.related_player_id)
                    for e in events
                ],
            )  # fmt: skip

    def insert_stats(
        self,
        match_id: int,
        lines: Sequence[PlayerLine],
        *,
        with_expected_goals: bool,
        written_at: datetime | None = None,
    ) -> None:
        """Insert stats rows.

        ``written_at`` overrides created_at/updated_at; used for backdated late arrivals.
        When it is None the column defaults (now()) apply.
        """
        columns = _STAT_COLUMNS + (", expected_goals" if with_expected_goals else "")
        n_values = len(columns.split(","))
        placeholders = ", ".join(["%s"] * n_values)
        timestamp_sql = "coalesce(%s::timestamptz, now())"
        rows = []
        for ln in lines:
            values: list[object] = [
                match_id, ln.player_id, ln.team_id, ln.is_starter, ln.minutes_played, ln.goals,
                ln.assists, ln.shots, ln.shots_on_target, ln.chances_created,
                ln.passes_attempted, ln.passes_completed, ln.tackles, ln.yellow_cards,
                ln.red_cards, ln.rating,
            ]  # fmt: skip
            if with_expected_goals:
                values.append(ln.expected_goals)
            rows.append([*values, written_at, written_at])
        with self._conn.cursor() as cur:
            cur.executemany(
                f"insert into laliga.player_match_stats ({columns}, created_at, updated_at) "  # noqa: S608
                f"values ({placeholders}, {timestamp_sql}, {timestamp_sql})",
                rows,
            )

    # ------------------------------------------------------------------ corrections
    def latest_stat_rows_before(self, season: str, matchweek: int) -> list[tuple[int, float]]:
        """(stat_id, rating) of the newest physical row per natural key in earlier weeks."""
        return self._conn.execute(
            """
            select stat_id, rating from (
                select distinct on (s.match_id, s.player_id) s.stat_id, s.rating
                from laliga.player_match_stats s
                join laliga.matches m on m.match_id = s.match_id
                where m.season = %s and m.matchweek < %s
                order by s.match_id, s.player_id, s.stat_id desc
            ) latest
            order by stat_id
            """,
            (season, matchweek),
        ).fetchall()

    def correct_stat_row(self, stat_id: int, new_rating: float) -> None:
        """Provider revises a stat line: one more chance created and a re-scored rating."""
        self._conn.execute(
            "update laliga.player_match_stats set chances_created = chances_created + 1, "
            "rating = %s where stat_id = %s",
            (new_rating, stat_id),
        )

    def assisted_goals_before(self, season: str, matchweek: int) -> list[tuple[int, int, int, int]]:
        """(event_id, match_id, team_id, assister_id) for assisted goals in earlier weeks."""
        return self._conn.execute(
            """
            select e.event_id, e.match_id, e.team_id, e.related_player_id
            from laliga.match_events e
            join laliga.matches m on m.match_id = e.match_id
            where m.season = %s and m.matchweek < %s
              and e.event_type = 'goal' and e.related_player_id is not null
            order by e.event_id
            """,
            (season, matchweek),
        ).fetchall()

    def assist_reassignment_candidates(
        self, match_id: int, team_id: int, exclude: Sequence[int]
    ) -> list[int]:
        """Outfield teammates with a stats row in that match (they were on the pitch)."""
        rows = self._conn.execute(
            """
            select distinct s.player_id
            from laliga.player_match_stats s
            join laliga.players p on p.player_id = s.player_id
            where s.match_id = %s and s.team_id = %s and p.position <> 'GK'
              and s.player_id <> all(%s)
            order by s.player_id
            """,
            (match_id, team_id, list(exclude)),
        ).fetchall()
        return [r[0] for r in rows]

    def scorer_of(self, event_id: int) -> int:
        row = self._conn.execute(
            "select player_id from laliga.match_events where event_id = %s", (event_id,)
        ).fetchone()
        if row is None:
            raise SimulatorError(f"match event {event_id} not found")
        return row[0]

    def reassign_assist(self, event_id: int, match_id: int, old: int, new: int) -> None:
        """Move an assist between players, keeping events and stats consistent.

        Only the newest physical stats row per player is corrected, as a real provider
        would; older duplicate rows keep stale values, which Silver must resolve.
        """
        self._conn.execute(
            "update laliga.match_events set related_player_id = %s where event_id = %s",
            (new, event_id),
        )
        for player_id, delta in ((old, -1), (new, 1)):
            self._conn.execute(
                """
                update laliga.player_match_stats
                set assists = assists + %(d)s, chances_created = chances_created + %(d)s
                where stat_id = (
                    select max(stat_id) from laliga.player_match_stats
                    where match_id = %(m)s and player_id = %(p)s
                )
                """,
                {"d": delta, "m": match_id, "p": player_id},
            )

    # ------------------------------------------------------------------ duplicates
    def duplicate_stats(self, stat_ids: Sequence[int]) -> int:
        """Feed resend: insert exact copies (new surrogate key, fresh timestamps)."""
        cur = self._conn.execute(
            f"insert into laliga.player_match_stats ({_STAT_COLUMNS}) "  # noqa: S608
            f"select {_STAT_COLUMNS} from laliga.player_match_stats where stat_id = any(%s)",
            (list(stat_ids),),
        )
        return cur.rowcount

    def stat_ids_for_matches(self, match_ids: Sequence[int]) -> list[int]:
        rows = self._conn.execute(
            "select stat_id from laliga.player_match_stats where match_id = any(%s) "
            "order by stat_id",
            (list(match_ids),),
        ).fetchall()
        return [r[0] for r in rows]

    def duplicate_eod(self, eod_ids: Sequence[int]) -> int:
        cur = self._conn.execute(
            f"insert into laliga.player_eod ({_EOD_COLUMNS}) "  # noqa: S608
            f"select {_EOD_COLUMNS} from laliga.player_eod where eod_id = any(%s)",
            (list(eod_ids),),
        )
        return cur.rowcount

    # ------------------------------------------------------------------ players
    def player_market_values(self) -> list[tuple[int, int]]:
        return self._conn.execute(
            "select player_id, market_value_eur from laliga.players order by player_id"
        ).fetchall()

    def update_market_value(self, player_id: int, value: int) -> None:
        self._conn.execute(
            "update laliga.players set market_value_eur = %s where player_id = %s",
            (value, player_id),
        )

    # ------------------------------------------------------------------ end-of-day snapshots
    def season_to_date_aggregates(
        self, season: str, first_day: date, last_day: date
    ) -> list[tuple[object, ...]]:
        """Season-to-date totals per player for each day, from de-duplicated stats.

        Kick-off dates are evaluated in Madrid local time, like the snapshot dates.
        """
        return self._conn.execute(
            """
            with days as (
                select generate_series(%(first)s::date, %(last)s::date, interval '1 day')::date
                       as snapshot_date
            ),
            dedup as (
                select distinct on (s.match_id, s.player_id)
                       s.player_id, s.minutes_played, s.goals, s.assists, s.chances_created,
                       s.yellow_cards, s.red_cards, s.rating,
                       (m.kickoff_at at time zone 'Europe/Madrid')::date as match_day
                from laliga.player_match_stats s
                join laliga.matches m on m.match_id = s.match_id
                where m.season = %(season)s
                order by s.match_id, s.player_id, s.updated_at desc, s.stat_id desc
            )
            select d.snapshot_date, p.player_id, p.team_id,
                   count(x.player_id)                    as appearances,
                   coalesce(sum(x.minutes_played), 0)    as minutes_played,
                   coalesce(sum(x.goals), 0)             as goals,
                   coalesce(sum(x.assists), 0)           as assists,
                   coalesce(sum(x.chances_created), 0)   as chances_created,
                   coalesce(sum(x.yellow_cards), 0)      as yellow_cards,
                   coalesce(sum(x.red_cards), 0)         as red_cards,
                   round(avg(x.rating), 1)               as avg_rating,
                   p.market_value_eur
            from days d
            cross join laliga.players p
            left join dedup x on x.player_id = p.player_id and x.match_day <= d.snapshot_date
            group by d.snapshot_date, p.player_id, p.team_id, p.market_value_eur
            order by d.snapshot_date, p.player_id
            """,
            {"season": season, "first": first_day, "last": last_day},
        ).fetchall()

    def insert_eod(self, rows: Sequence[EodRow]) -> list[int]:
        with self._conn.cursor() as cur:
            cur.executemany(
                f"insert into laliga.player_eod ({_EOD_COLUMNS}) "  # noqa: S608
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning eod_id",
                [
                    (r.snapshot_date, r.player_id, r.team_id, r.appearances, r.minutes_played,
                     r.goals, r.assists, r.chances_created, r.yellow_cards, r.red_cards,
                     r.avg_rating, r.market_value_eur, r.fitness_status)
                    for r in rows
                ],
                returning=True,
            )  # fmt: skip
            ids: list[int] = []
            while True:
                fetched = cur.fetchone()
                if fetched is not None:
                    ids.append(fetched[0])
                if not cur.nextset():
                    break
            return ids
