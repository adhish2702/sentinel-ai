"""Small in-memory frames. Nothing here touches a database."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from shared.db.models import FLOAT_STATS, STAT_COLUMNS

POSITIONS = {
    "GK": ["Goalkeeper"], "DF": ["Left Center Back", "Right Back", "Left Back", "Right Center Back"],
    "MF": ["Center Defensive Midfield", "Left Center Midfield", "Center Attacking Midfield", "Right Midfield"],
    "FW": ["Center Forward", "Left Wing", "Right Wing"],
}


def make_match(match_id: int, date: str, home: int, away: int, score: tuple[int, int], season: str = "2015/2016",
               competition: int = 1, half: tuple[int, int] | None = (0, 0)) -> dict:
    hg, ag = score
    return {"id": match_id, "competition_id": competition, "season": season, "date": dt.date.fromisoformat(date),
            "home_team_id": home, "away_team_id": away, "home_goals": hg, "away_goals": ag,
            "home_goals_ht": None if half is None else half[0], "away_goals_ht": None if half is None else half[1],
            "result": "H" if hg > ag else "A" if ag > hg else "D"}


def simulate_seasons(first: int, last: int, teams: int = 8, leagues: int = 2, seed: int = 0, days_between: int = 3) -> pd.DataFrame:
    """Round-robin seasons with fixed team strengths, four matches per match day."""
    rng, rows, match_id = np.random.default_rng(seed), [], 1
    for league in range(1, leagues + 1):
        ids = [league * 100 + i for i in range(teams)]
        strength = dict(zip(ids, rng.normal(0, 0.45, teams), strict=True))
        for year in range(first, last + 1):
            fixtures = [(h, a) for h in ids for a in ids if h != a]
            rng.shuffle(fixtures)
            for n, (home, away) in enumerate(fixtures):
                day = dt.date(year, 8, 15) + dt.timedelta(days=days_between * (n // 4))
                goals = (int(rng.poisson(np.exp(0.35 + strength[home] - strength[away]))),
                         int(rng.poisson(np.exp(0.1 + strength[away] - strength[home]))))
                rows.append(make_match(match_id, day.isoformat(), int(home), int(away), goals, f"{year}/{year + 1}", league))
                match_id += 1
    return pd.DataFrame(rows).sort_values(["date", "id"]).reset_index(drop=True)


@pytest.fixture(scope="session")
def matches() -> pd.DataFrame:
    return simulate_seasons(2014, 2017)


@pytest.fixture(scope="session")
def season_stats() -> pd.DataFrame:
    """200 random but plausible player seasons, 50 per position group."""
    rng, rows, player_id = np.random.default_rng(1), [], 1
    for group, positions in POSITIONS.items():
        for i in range(50):
            minutes = float(rng.integers(950, 3400)) if i > 2 else 400.0
            row = {"id": player_id, "player_id": 1000 + player_id, "competition_id": 1 + i % 2, "season": "2015/2016",
                   "team_id": 100 + i % 8, "team": f"Team {i % 8}", "competition": "League", "position": positions[i % len(positions)],
                   "position_group": group, "matches": 30, "starts": 28, "minutes": minutes,
                   "name": f"Player {player_id}", "short_name": f"Player {player_id}"}
            level = rng.gamma(2.0, 0.5)
            row |= {c: (float(rng.gamma(2, 1) * level) if c in FLOAT_STATS else int(rng.poisson(12 * level) + 1))
                    for c in STAT_COLUMNS}
            row["passes"] = int(rng.integers(400, 2200))
            row["passes_completed"] = int(row["passes"] * rng.uniform(0.6, 0.92))
            for whole, part in (("shots", "shots_on_target"), ("dribbles", "dribbles_completed"), ("tackles", "tackles_won"),
                                ("long_balls", "long_balls_completed"), ("crosses", "crosses_completed")):
                row[whole] = row[whole] + 15
                row[part] = int(row[whole] * rng.uniform(0.2, 0.8))
            if group == "GK":
                row["shots_on_target_faced"] = int(rng.integers(40, 180))
                row["saves"] = int(row["shots_on_target_faced"] * rng.uniform(0.55, 0.85))
                row["xg_faced"] = row["shots_on_target_faced"] * 0.16
            grid = rng.dirichlet(np.ones(96)).reshape(12, 8)
            row["touch_grid"] = grid.tolist()
            rows.append(row)
            player_id += 1
    return pd.DataFrame(rows)


@pytest.fixture
def player_match() -> pd.DataFrame:
    """One quiet row per position group, 90 minutes each."""
    rows = []
    for i, group in enumerate(POSITIONS):
        row = {"player_id": i, "match_id": 1, "team_id": 1, "position": POSITIONS[group][0], "started": True, "minutes": 90.0}
        rows.append(row | {c: 0.0 if c in FLOAT_STATS else 0 for c in STAT_COLUMNS} | {"passes": 40, "passes_completed": 32})
    return pd.DataFrame(rows)
