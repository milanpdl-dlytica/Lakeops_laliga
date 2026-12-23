import random
from collections import Counter

import pytest

from laliga_simulator.match_engine import (
    FORMATION,
    MatchResult,
    SquadPlayer,
    TeamSide,
    poisson,
    simulate_match,
)
from laliga_simulator.squad import SQUAD_COMPOSITION


def _squad(team_id: int) -> list[SquadPlayer]:
    players, next_id = [], team_id * 100
    for position, count in SQUAD_COMPOSITION.items():
        for _ in range(count):
            players.append(SquadPlayer(next_id, team_id, position))
            next_id += 1
    return players


HOME = TeamSide(1, 90, _squad(1))
AWAY = TeamSide(2, 65, _squad(2))


def _play(seed: int) -> MatchResult:
    return simulate_match(HOME, AWAY, 50_000, random.Random(seed))


SEEDS = range(300)


@pytest.mark.parametrize("seed", SEEDS)
def test_score_matches_goal_events_and_player_goals(seed):
    result = _play(seed)
    goal_events = Counter(e.team_id for e in result.events if e.event_type == "goal")
    player_goals = Counter()
    for line in result.lines:
        player_goals[line.team_id] += line.goals
    assert goal_events[1] == player_goals[1] == result.home_score
    assert goal_events[2] == player_goals[2] == result.away_score


@pytest.mark.parametrize("seed", SEEDS)
def test_assists_match_events(seed):
    result = _play(seed)
    assists = Counter(
        e.related_player_id for e in result.events if e.event_type == "goal" and e.related_player_id
    )
    for line in result.lines:
        assert line.assists == assists[line.player_id]


@pytest.mark.parametrize("seed", SEEDS)
def test_every_event_player_has_a_stats_line(seed):
    result = _play(seed)
    played = {line.player_id for line in result.lines}
    for event in result.events:
        assert event.player_id in played
        if event.event_type == "goal" and event.related_player_id is not None:
            assert event.related_player_id in played
            assert event.related_player_id != event.player_id


@pytest.mark.parametrize("seed", SEEDS)
def test_lines_respect_source_check_constraints(seed):
    for line in _play(seed).lines:
        assert 0 < line.minutes_played <= 90
        assert line.goals <= line.shots_on_target <= line.shots
        assert line.passes_completed <= line.passes_attempted
        assert line.assists <= line.chances_created
        assert 3.0 <= line.rating <= 10.0
        assert line.yellow_cards in (0, 1)
        assert line.red_cards in (0, 1)
        assert 0 <= line.expected_goals < 10


@pytest.mark.parametrize("seed", SEEDS)
def test_lineup_shape(seed):
    result = _play(seed)
    for team in (1, 2):
        starters = [ln for ln in result.lines if ln.team_id == team and ln.is_starter]
        subs = [ln for ln in result.lines if ln.team_id == team and not ln.is_starter]
        assert len(starters) == sum(FORMATION.values())
        assert 3 <= len(subs) <= 5
        sub_events = [
            e for e in result.events if e.team_id == team and e.event_type == "substitution"
        ]
        assert len(sub_events) == len(subs)


def test_is_deterministic_for_a_seed():
    assert _play(11) == _play(11)


def test_stronger_home_side_wins_more_often():
    results = [_play(seed) for seed in range(500)]
    home_wins = sum(r.home_score > r.away_score for r in results)
    away_wins = sum(r.home_score < r.away_score for r in results)
    assert home_wins > 2 * away_wins


def test_poisson_mean_is_close_to_lambda():
    rng = random.Random(0)
    samples = [poisson(1.5, rng) for _ in range(20_000)]
    assert abs(sum(samples) / len(samples) - 1.5) < 0.05
