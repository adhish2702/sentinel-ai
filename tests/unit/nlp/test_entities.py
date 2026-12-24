"""Names: nicknames, accents, partial and ambiguous names. Teams come from a dictionary, not from a database."""

from __future__ import annotations

import pytest

from nlp_engine.tools import store
from nlp_engine.tools.entities import find_competition, find_score, find_season, resolve_player, resolve_team
from nlp_engine.tools.store import TeamInfo
from tests.integration.seed import OZIL, SEASON_ID

CLUBS = {
    1: ("Barcelona", "Spain"), 2: ("Espanyol", "Spain"), 3: ("Real Madrid", "Spain"), 4: ("Atlético Madrid", "Spain"),
    5: ("Inter", "Italy"), 6: ("AC Milan", "Italy"), 7: ("Manchester United", "England"), 8: ("Manchester City", "England"),
    9: ("Tottenham Hotspur", "England"), 10: ("Athletic Club", "Spain"),
}
# as openfootball writes them; the long form of Espanyol also contains "Barcelona"
SOURCE = {1: "FC Barcelona", 2: "RCD Espanyol de Barcelona", 3: "Real Madrid CF", 5: "FC Internazionale Milano"}


@pytest.fixture
def clubs(monkeypatch):
    teams = {i: TeamInfo(i, name, SOURCE.get(i, name), country) for i, (name, country) in CLUBS.items()}
    monkeypatch.setattr(store, "teams", lambda: teams)


@pytest.mark.parametrize(("written", "club"), [
    ("Barca", "Barcelona"), ("Barça", "Barcelona"), ("barcelona", "Barcelona"), ("FC Barcelona", "Barcelona"),
    ("Espanyol", "Espanyol"), ("RCD Espanyol", "Espanyol"), ("Spurs", "Tottenham Hotspur"), ("Man City", "Manchester City"),
    ("Man Utd", "Manchester United"), ("atletico madrid", "Atlético Madrid"), ("Milan", "AC Milan"),
    ("Real Madird", "Real Madrid"),
])
def test_club_names(clubs, written, club):
    found = resolve_team(written).match
    assert found is not None, f"{written} was not found"
    assert found.name == club


def test_an_ambiguous_club_is_not_guessed(clubs):
    found = resolve_team("Manchester")
    assert found.match is None
    assert {t.name for t in found.candidates} == {"Manchester United", "Manchester City"}


def test_an_unknown_club_is_not_matched(clubs):
    found = resolve_team("Wakanda Rovers")
    assert found.match is None
    assert not found.candidates


@pytest.mark.parametrize("written", ["Özil", "ozil", "Mesut Ozil", "Mesut Özil"])
def test_player_names_ignore_accents(world, written):
    assert resolve_player(written).match.id == SEASON_ID[OZIL]


def test_unknown_player(world):
    assert resolve_player("Zinedine Zidane").match is None


def test_seasons_scores_and_leagues(world):
    assert find_season("top scorers 2015/16") == "2015/2016"
    assert find_season("in 2015-2016") == "2015/2016"
    assert find_score("Summarize Barcelona 4-0 Real Madrid") == (4, 0)
    assert find_score("the 2015-16 season") is None
    assert find_competition("premier league").name == "Premier League"
