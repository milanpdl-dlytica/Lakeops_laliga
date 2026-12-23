"""Fixture generation: double round-robin (circle method) + kickoff slots. Pure functions."""

from __future__ import annotations

import random
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MADRID = ZoneInfo("Europe/Madrid")

# (days after the matchweek's Friday, local kickoff time) for the 10 games of a round.
KICKOFF_SLOTS: tuple[tuple[int, time], ...] = (
    (0, time(21, 0)),
    (1, time(14, 0)), (1, time(16, 15)), (1, time(18, 30)), (1, time(21, 0)),
    (2, time(14, 0)), (2, time(16, 15)), (2, time(18, 30)), (2, time(21, 0)),
    (3, time(21, 0)),
)  # fmt: skip

Round = list[tuple[int, int]]  # (home_team_id, away_team_id)


def double_round_robin(team_ids: Sequence[int], rng: random.Random) -> list[Round]:
    """Every team meets every other team twice (once at home), one game per round."""
    teams = list(team_ids)
    if len(teams) % 2 != 0:
        raise ValueError("round robin needs an even number of teams")
    rng.shuffle(teams)
    n = len(teams)
    first_half: list[Round] = []
    for round_index in range(n - 1):
        pairs: Round = []
        for i in range(n // 2):
            a, b = teams[i], teams[n - 1 - i]
            swap = (round_index if i == 0 else i) % 2 == 1
            pairs.append((b, a) if swap else (a, b))
        first_half.append(pairs)
        # rotate every team except the first one
        teams = [teams[0], teams[-1], *teams[1:-1]]
    second_half = [[(away, home) for home, away in rnd] for rnd in first_half]
    return first_half + second_half


def matchweek_friday(season_start: date, matchweek: int) -> date:
    return season_start + timedelta(weeks=matchweek - 1)


def kickoff_for(season_start: date, matchweek: int, slot: int) -> datetime:
    day_offset, local_time = KICKOFF_SLOTS[slot]
    day = matchweek_friday(season_start, matchweek) + timedelta(days=day_offset)
    return datetime.combine(day, local_time, tzinfo=MADRID)


def snapshot_window(season_start: date, matchweek: int) -> tuple[date, date]:
    """The 7 end-of-day snapshot dates belonging to a matchweek: Tuesday..Monday."""
    friday = matchweek_friday(season_start, matchweek)
    return friday - timedelta(days=3), friday + timedelta(days=3)
