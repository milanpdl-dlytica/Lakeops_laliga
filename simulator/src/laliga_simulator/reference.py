"""Static reference data: the 20 clubs of the 2025-26 La Liga season.

Club facts (city, stadium, founding year) are public; capacities are approximate.
``strength`` is a hidden simulator parameter (0-100) that shapes match results. It is
NOT written to the source database: it is the "ground truth" a real source never exposes.
All players are fictional.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Club:
    team_id: int
    team_name: str
    short_name: str
    city: str
    stadium: str
    stadium_capacity: int
    founded_year: int
    strength: int


CLUBS: tuple[Club, ...] = (
    Club(1, "Real Madrid", "RMA", "Madrid", "Santiago Bernabéu", 83000, 1902, 92),
    Club(2, "FC Barcelona", "FCB", "Barcelona", "Camp Nou", 99000, 1899, 93),
    Club(3, "Atlético Madrid", "ATM", "Madrid", "Metropolitano", 70000, 1903, 85),
    Club(4, "Athletic Club", "ATH", "Bilbao", "San Mamés", 53000, 1898, 78),
    Club(5, "Villarreal CF", "VIL", "Villarreal", "Estadio de la Cerámica", 23000, 1923, 79),
    Club(6, "Real Betis", "BET", "Seville", "Benito Villamarín", 60000, 1907, 75),
    Club(7, "RC Celta", "CEL", "Vigo", "Balaídos", 24000, 1923, 70),
    Club(8, "Rayo Vallecano", "RAY", "Madrid", "Estadio de Vallecas", 14000, 1924, 66),
    Club(9, "CA Osasuna", "OSA", "Pamplona", "El Sadar", 23000, 1920, 67),
    Club(10, "RCD Mallorca", "MLL", "Palma", "Son Moix", 23000, 1916, 65),
    Club(11, "Real Sociedad", "RSO", "San Sebastián", "Anoeta", 39000, 1909, 72),
    Club(12, "Valencia CF", "VAL", "Valencia", "Mestalla", 49000, 1919, 68),
    Club(13, "Getafe CF", "GET", "Getafe", "Coliseum", 16000, 1983, 64),
    Club(14, "RCD Espanyol", "ESP", "Cornellà de Llobregat", "RCDE Stadium", 40000, 1900, 66),
    Club(15, "Deportivo Alavés", "ALA", "Vitoria-Gasteiz", "Mendizorroza", 19000, 1921, 63),
    Club(16, "Girona FC", "GIR", "Girona", "Montilivi", 14000, 1930, 65),
    Club(17, "Sevilla FC", "SEV", "Seville", "Ramón Sánchez-Pizjuán", 43000, 1890, 67),
    Club(18, "Levante UD", "LEV", "Valencia", "Ciutat de València", 26000, 1909, 61),
    Club(19, "Elche CF", "ELC", "Elche", "Martínez Valero", 31000, 1923, 62),
    Club(20, "Real Oviedo", "OVI", "Oviedo", "Carlos Tartiere", 30000, 1926, 60),
)

CLUBS_BY_ID: dict[int, Club] = {club.team_id: club for club in CLUBS}
