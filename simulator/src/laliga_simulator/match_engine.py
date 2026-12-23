"""Deterministic football match simulation. Pure: no I/O, no clock, only the given RNG.

Guarantees (enforced by unit tests, relied upon by downstream data-quality checks):
  * score == number of goal events per team == sum of player goals per team
  * every goal scorer / assister / carded player was on the pitch at that minute
  * per-player stats satisfy the source table CHECK constraints
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field

FULL_TIME = 90
_FULL_TIME_END = FULL_TIME + 1  # stints are half-open [start, end)

FORMATION: dict[str, int] = {"GK": 1, "DEF": 4, "MID": 4, "FWD": 2}
_SCORER_WEIGHT = {"GK": 0.0, "DEF": 1.0, "MID": 3.0, "FWD": 6.0}
_ASSIST_WEIGHT = {"GK": 0.1, "DEF": 2.0, "MID": 4.0, "FWD": 3.0}
_SHOTS_PER_90 = {"GK": 0.0, "DEF": 0.4, "MID": 1.0, "FWD": 2.2}
_CHANCES_PER_90 = {"GK": 0.05, "DEF": 0.4, "MID": 1.3, "FWD": 1.0}
_PASSES_PER_90 = {"GK": 30, "DEF": 55, "MID": 60, "FWD": 28}
_TACKLES_PER_90 = {"GK": 0.1, "DEF": 2.2, "MID": 1.8, "FWD": 0.6}
_XG_PER_SHOT = {"GK": 0.0, "DEF": 0.06, "MID": 0.08, "FWD": 0.12}
_ASSIST_PROBABILITY = 0.75
_RED_CARD_PROBABILITY = 0.06
_HOME_ADVANTAGE = 1.2


@dataclass(frozen=True)
class SquadPlayer:
    player_id: int
    team_id: int
    position: str


@dataclass(frozen=True)
class TeamSide:
    team_id: int
    strength: int
    squad: Sequence[SquadPlayer]


@dataclass(frozen=True)
class MatchEvent:
    minute: int
    event_type: str  # goal | yellow_card | red_card | substitution
    team_id: int
    player_id: int
    related_player_id: int | None = None


@dataclass(frozen=True)
class PlayerLine:
    player_id: int
    team_id: int
    is_starter: bool
    minutes_played: int
    goals: int
    assists: int
    shots: int
    shots_on_target: int
    chances_created: int
    passes_attempted: int
    passes_completed: int
    tackles: int
    yellow_cards: int
    red_cards: int
    rating: float
    expected_goals: float


@dataclass(frozen=True)
class MatchResult:
    home_score: int
    away_score: int
    attendance: int
    events: tuple[MatchEvent, ...]
    lines: tuple[PlayerLine, ...]


@dataclass
class _Stint:
    player: SquadPlayer
    start: int
    end: int
    is_starter: bool
    goals: int = 0
    assists: int = 0
    yellow: int = 0
    red: int = 0

    def on_pitch(self, minute: int) -> bool:
        return self.start <= minute < self.end

    @property
    def minutes(self) -> int:
        return min(self.end, FULL_TIME) - self.start


@dataclass
class _TeamSheet:
    side: TeamSide
    stints: dict[int, _Stint] = field(default_factory=dict)
    events: list[MatchEvent] = field(default_factory=list)

    def on_pitch(self, minute: int) -> list[_Stint]:
        return [s for s in self.stints.values() if s.on_pitch(minute)]


def poisson(lam: float, rng: random.Random) -> int:
    """Knuth's algorithm; fine for the small lambdas used here."""
    threshold, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= threshold:
            return k
        k += 1


def _binomial(n: int, p: float, rng: random.Random) -> int:
    return sum(rng.random() < p for _ in range(n))


def _pick(stints: list[_Stint], weights: dict[str, float], rng: random.Random) -> _Stint:
    return rng.choices(stints, weights=[weights[s.player.position] for s in stints])[0]


def _build_team_sheet(side: TeamSide, rng: random.Random) -> _TeamSheet:
    sheet = _TeamSheet(side)
    by_position: dict[str, list[SquadPlayer]] = {pos: [] for pos in FORMATION}
    for player in side.squad:
        by_position[player.position].append(player)

    starters: list[SquadPlayer] = []
    for position, count in FORMATION.items():
        starters.extend(rng.sample(by_position[position], count))
    for player in starters:
        sheet.stints[player.player_id] = _Stint(player, 0, _FULL_TIME_END, is_starter=True)

    if rng.random() < _RED_CARD_PROBABILITY:
        victim = sheet.stints[rng.choice([p for p in starters if p.position != "GK"]).player_id]
        minute = rng.randint(20, 89)
        victim.end, victim.red = minute, 1
        sheet.events.append(MatchEvent(minute, "red_card", side.team_id, victim.player.player_id))

    starter_ids = {p.player_id for p in starters}
    bench = [p for p in side.squad if p.player_id not in starter_ids and p.position != "GK"]
    rng.shuffle(bench)
    for minute in sorted(rng.randint(46, 88) for _ in range(rng.randint(3, 5))):
        candidates = [
            s
            for s in sheet.stints.values()
            if s.is_starter
            and s.player.position != "GK"
            and s.end == _FULL_TIME_END
            and s.on_pitch(minute)
        ]
        if not candidates or not bench:
            break
        off, on = rng.choice(candidates), bench.pop()
        off.end = minute
        sheet.stints[on.player_id] = _Stint(on, minute, _FULL_TIME_END, is_starter=False)
        sheet.events.append(
            MatchEvent(minute, "substitution", side.team_id, on.player_id, off.player.player_id)
        )
    return sheet


def _score_goals(sheet: _TeamSheet, lam: float, rng: random.Random) -> int:
    goals = min(poisson(lam, rng), 7)
    for minute in sorted(rng.randint(1, FULL_TIME) for _ in range(goals)):
        on_pitch = sheet.on_pitch(minute)
        scorer = _pick(on_pitch, _SCORER_WEIGHT, rng)
        scorer.goals += 1
        assister_id = None
        teammates = [s for s in on_pitch if s is not scorer and s.player.position != "GK"]
        if teammates and rng.random() < _ASSIST_PROBABILITY:
            assister = _pick(teammates, _ASSIST_WEIGHT, rng)
            assister.assists += 1
            assister_id = assister.player.player_id
        sheet.events.append(
            MatchEvent(minute, "goal", sheet.side.team_id, scorer.player.player_id, assister_id)
        )
    return goals


def _book_players(sheet: _TeamSheet, rng: random.Random) -> None:
    for minute in sorted(rng.randint(5, FULL_TIME) for _ in range(poisson(1.8, rng))):
        candidates = [s for s in sheet.on_pitch(minute) if s.yellow == 0]
        if not candidates:
            continue
        booked = rng.choice(candidates)
        booked.yellow = 1
        sheet.events.append(
            MatchEvent(minute, "yellow_card", sheet.side.team_id, booked.player.player_id)
        )


def _player_line(stint: _Stint, result_bonus: float, rng: random.Random) -> PlayerLine:
    pos, frac = stint.player.position, stint.minutes / FULL_TIME
    extra_shots = poisson(_SHOTS_PER_90[pos] * frac, rng)
    shots = stint.goals + extra_shots
    shots_on_target = stint.goals + _binomial(extra_shots, 0.33, rng)
    chances = stint.assists + poisson(_CHANCES_PER_90[pos] * frac, rng)
    passes = max(0, round(rng.gauss(_PASSES_PER_90[pos] * frac, 6 * frac)))
    accuracy = min(0.97, max(0.5, rng.gauss(0.82, 0.06)))
    xg = stint.goals * 0.3 + extra_shots * _XG_PER_SHOT[pos] + abs(rng.gauss(0, 0.03))
    rating = (
        6.2
        + 0.9 * stint.goals
        + 0.5 * stint.assists
        + 0.1 * (chances - stint.assists)
        - 0.2 * stint.yellow
        - 2.0 * stint.red
        + result_bonus
        + rng.gauss(0, 0.4)
    )
    return PlayerLine(
        player_id=stint.player.player_id,
        team_id=stint.player.team_id,
        is_starter=stint.is_starter,
        minutes_played=stint.minutes,
        goals=stint.goals,
        assists=stint.assists,
        shots=shots,
        shots_on_target=shots_on_target,
        chances_created=chances,
        passes_attempted=passes,
        passes_completed=round(passes * accuracy),
        tackles=poisson(_TACKLES_PER_90[pos] * frac, rng),
        yellow_cards=stint.yellow,
        red_cards=stint.red,
        rating=round(min(10.0, max(3.0, rating)), 1),
        expected_goals=round(min(xg, 9.99), 2),
    )


def _expected_goals(attack: int, defence: int, home: bool) -> float:
    lam = 1.25 * (attack / defence) ** 1.6 * (_HOME_ADVANTAGE if home else 1.0)
    return min(3.5, max(0.25, lam))


def simulate_match(
    home: TeamSide, away: TeamSide, stadium_capacity: int, rng: random.Random
) -> MatchResult:
    home_sheet = _build_team_sheet(home, rng)
    away_sheet = _build_team_sheet(away, rng)
    home_score = _score_goals(home_sheet, _expected_goals(home.strength, away.strength, True), rng)
    away_score = _score_goals(away_sheet, _expected_goals(away.strength, home.strength, False), rng)
    _book_players(home_sheet, rng)
    _book_players(away_sheet, rng)

    lines: list[PlayerLine] = []
    for sheet, scored, conceded in (
        (home_sheet, home_score, away_score),
        (away_sheet, away_score, home_score),
    ):
        bonus = 0.3 if scored > conceded else (-0.3 if scored < conceded else 0.0)
        lines.extend(
            _player_line(stint, bonus, rng) for stint in sheet.stints.values() if stint.minutes > 0
        )

    events = sorted(
        home_sheet.events + away_sheet.events, key=lambda e: (e.minute, e.team_id, e.event_type)
    )
    return MatchResult(
        home_score=home_score,
        away_score=away_score,
        attendance=int(stadium_capacity * rng.uniform(0.72, 0.99)),
        events=tuple(events),
        lines=tuple(lines),
    )
