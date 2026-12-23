import random
from collections import Counter
from datetime import date

import pytest

from laliga_simulator.schedule import double_round_robin, kickoff_for, snapshot_window

TEAMS = list(range(1, 21))


@pytest.fixture
def rounds():
    return double_round_robin(TEAMS, random.Random(1))


def test_has_38_rounds_of_10_games(rounds):
    assert len(rounds) == 38
    assert all(len(r) == 10 for r in rounds)


def test_every_team_plays_exactly_once_per_round(rounds):
    for rnd in rounds:
        teams = [t for game in rnd for t in game]
        assert sorted(teams) == TEAMS


def test_every_ordered_pairing_happens_exactly_once(rounds):
    pairings = Counter(game for rnd in rounds for game in rnd)
    assert len(pairings) == 20 * 19
    assert set(pairings.values()) == {1}


def test_home_games_are_balanced(rounds):
    home_counts = Counter(home for rnd in rounds for home, _ in rnd)
    assert set(home_counts.values()) == {19}


def test_is_deterministic_for_a_seed():
    assert double_round_robin(TEAMS, random.Random(7)) == double_round_robin(
        TEAMS, random.Random(7)
    )


def test_rejects_odd_number_of_teams():
    with pytest.raises(ValueError, match="even"):
        double_round_robin([1, 2, 3], random.Random(1))


def test_kickoffs_fall_friday_to_monday_in_madrid_time():
    season_start = date(2025, 8, 15)  # Friday
    days = {kickoff_for(season_start, 3, slot).weekday() for slot in range(10)}
    assert days == {4, 5, 6, 0}
    assert kickoff_for(season_start, 1, 0).tzinfo is not None


def test_snapshot_window_is_tuesday_to_monday():
    first, last = snapshot_window(date(2025, 8, 15), 2)
    assert (first.weekday(), last.weekday()) == (1, 0)
    assert (last - first).days == 6
