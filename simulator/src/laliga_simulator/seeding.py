"""Use-case: seed reference data (clubs, squads, the full 380-match fixture list)."""

from __future__ import annotations

import random
from dataclasses import dataclass

import psycopg
import structlog

from laliga_simulator.db import acquire_lock
from laliga_simulator.exceptions import AlreadySeededError
from laliga_simulator.reference import CLUBS, CLUBS_BY_ID
from laliga_simulator.repository import NewFixture, SourceRepository
from laliga_simulator.schedule import double_round_robin, kickoff_for
from laliga_simulator.settings import SimulatorSettings
from laliga_simulator.squad import NameFactory, generate_squad

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class SeedReport:
    teams: int
    players: int
    fixtures: int


def seed_source(conn: psycopg.Connection, settings: SimulatorSettings) -> SeedReport:
    repo = SourceRepository(conn)
    with conn.transaction():
        acquire_lock(conn)
        repo.ensure_migrated()
        if repo.is_seeded():
            raise AlreadySeededError("source already seeded; use `laliga-sim reset` to start over")

        names = NameFactory(settings.seed)
        squad_rng = random.Random(f"{settings.seed}:squads")
        players = [
            player
            for club in CLUBS
            for player in generate_squad(club, squad_rng, names, settings.season_start)
        ]

        schedule_rng = random.Random(f"{settings.seed}:schedule")
        referees = [names.referee() for _ in range(20)]
        fixtures = []
        for matchweek, fixtures_in_round in enumerate(
            double_round_robin([c.team_id for c in CLUBS], schedule_rng), start=1
        ):
            for slot, (home, away) in enumerate(fixtures_in_round):
                fixtures.append(
                    NewFixture(
                        season=settings.season,
                        matchweek=matchweek,
                        kickoff_at=kickoff_for(settings.season_start, matchweek, slot),
                        home_team_id=home,
                        away_team_id=away,
                        venue=CLUBS_BY_ID[home].stadium,
                        referee=schedule_rng.choice(referees),
                    )
                )

        repo.insert_teams(CLUBS)
        repo.insert_players(players)
        repo.insert_fixtures(fixtures)

    report = SeedReport(teams=len(CLUBS), players=len(players), fixtures=len(fixtures))
    log.info("source_seeded", **report.__dict__)
    return report
