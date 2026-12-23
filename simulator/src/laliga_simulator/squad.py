"""Fictional squad generation. Pure and deterministic for a given seed."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

from faker import Faker

from laliga_simulator.reference import Club

SQUAD_COMPOSITION: dict[str, int] = {"GK": 3, "DEF": 8, "MID": 8, "FWD": 6}

# (Faker locale, nationality, weight)
_ORIGINS: tuple[tuple[str, str, float], ...] = (
    ("es_ES", "Spain", 0.60),
    ("es_AR", "Argentina", 0.07),
    ("pt_BR", "Brazil", 0.07),
    ("fr_FR", "France", 0.07),
    ("pt_PT", "Portugal", 0.05),
    ("de_DE", "Germany", 0.04),
    ("nl_NL", "Netherlands", 0.05),
    ("en_GB", "England", 0.05),
)
_POSITION_VALUE_FACTOR = {"GK": 0.6, "DEF": 0.8, "MID": 1.0, "FWD": 1.2}
_POSITION_HEIGHT = {"GK": 190, "DEF": 184, "MID": 178, "FWD": 180}


@dataclass(frozen=True)
class NewPlayer:
    team_id: int
    full_name: str
    position: str
    nationality: str
    date_of_birth: date
    shirt_number: int
    preferred_foot: str
    height_cm: int
    market_value_eur: int
    contract_until: date


class NameFactory:
    """Seeded fictional names, one Faker instance per locale."""

    def __init__(self, seed: int) -> None:
        self._fakers: dict[str, Faker] = {}
        for offset, (locale, _, _) in enumerate(_ORIGINS):
            faker = Faker(locale)
            faker.seed_instance(seed + offset)
            self._fakers[locale] = faker

    def person(self, rng: random.Random) -> tuple[str, str]:
        locale, nationality, _ = rng.choices(_ORIGINS, weights=[o[2] for o in _ORIGINS])[0]
        faker = self._fakers[locale]
        return f"{faker.first_name_male()} {faker.last_name()}", nationality

    def referee(self) -> str:
        faker = self._fakers["es_ES"]
        return f"{faker.first_name_male()} {faker.last_name()} {faker.last_name()}"


def generate_squad(
    club: Club, rng: random.Random, names: NameFactory, season_start: date
) -> list[NewPlayer]:
    shirt_numbers = iter(rng.sample(range(1, 41), sum(SQUAD_COMPOSITION.values())))
    players = []
    for position, count in SQUAD_COMPOSITION.items():
        for _ in range(count):
            full_name, nationality = names.person(rng)
            age_days = rng.randint(18 * 365, 35 * 365)
            base_value = club.strength**2 * 2_500 * _POSITION_VALUE_FACTOR[position]
            market_value = int(base_value * rng.lognormvariate(0.0, 0.6) // 100_000 * 100_000)
            players.append(
                NewPlayer(
                    team_id=club.team_id,
                    full_name=full_name,
                    position=position,
                    nationality=nationality,
                    date_of_birth=season_start - timedelta(days=age_days),
                    shirt_number=next(shirt_numbers),
                    preferred_foot=rng.choices(["right", "left", "both"], [0.7, 0.25, 0.05])[0],
                    height_cm=max(160, min(205, round(rng.gauss(_POSITION_HEIGHT[position], 5)))),
                    market_value_eur=max(market_value, 100_000),
                    contract_until=date(season_start.year + rng.randint(1, 5), 6, 30),
                )
            )
    return players
