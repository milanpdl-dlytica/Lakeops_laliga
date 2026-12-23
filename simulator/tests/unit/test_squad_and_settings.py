import random
from datetime import date

import pytest
from pydantic import ValidationError

from laliga_simulator.exceptions import SimulatorError
from laliga_simulator.migrator import EVOLUTIONS_DIR, MIGRATIONS_DIR, discover, parse_filename
from laliga_simulator.reference import CLUBS
from laliga_simulator.settings import SimulatorSettings
from laliga_simulator.squad import SQUAD_COMPOSITION, NameFactory, generate_squad

SEASON_START = date(2025, 8, 15)


def test_squad_has_expected_composition_and_unique_shirts():
    squad = generate_squad(CLUBS[0], random.Random(1), NameFactory(1), SEASON_START)
    assert len(squad) == sum(SQUAD_COMPOSITION.values())
    for position, count in SQUAD_COMPOSITION.items():
        assert sum(p.position == position for p in squad) == count
    assert len({p.shirt_number for p in squad}) == len(squad)
    assert all(p.market_value_eur >= 100_000 for p in squad)


def test_squad_is_deterministic_for_a_seed():
    def build():
        return generate_squad(CLUBS[3], random.Random(5), NameFactory(5), SEASON_START)

    assert build() == build()


def test_twenty_clubs_with_unique_ids_and_short_names():
    assert len(CLUBS) == 20
    assert len({c.team_id for c in CLUBS}) == 20
    assert len({c.short_name for c in CLUBS}) == 20


def test_settings_hide_the_database_password():
    settings = SimulatorSettings(database_url="postgresql://u:s3cret@h/db", _env_file=None)
    assert "s3cret" not in repr(settings)


def test_settings_require_database_url(monkeypatch):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    with pytest.raises(ValidationError):
        SimulatorSettings(_env_file=None)


@pytest.mark.parametrize(
    ("field", "value"),
    [("season", "2025"), ("season_start", date(2025, 8, 16)), ("duplicate_rate", 0.9)],
)
def test_settings_reject_invalid_values(field, value):
    with pytest.raises(ValidationError):
        SimulatorSettings(database_url="postgresql://x", _env_file=None, **{field: value})


def test_packaged_migrations_are_discoverable_and_ordered():
    assert discover(MIGRATIONS_DIR)[0].version == "V001"
    assert discover(EVOLUTIONS_DIR)[0].version == "E001"


def test_rejects_badly_named_migration_files():
    with pytest.raises(SimulatorError):
        parse_filename("001_create.sql")
