"""Match page: team statistics, shots and player rows."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd
from sqlalchemy import Executable, and_, select, text
from sqlalchemy.orm import Session

from backend.core.engines import engine
from backend.core.errors import NotFound
from backend.schemas.api import MatchDetail, PlayerMatchRow, ShotOut, TeamMatchStats
from backend.services.reference import match_fields, reference
from shared.db.models import Match, MatchTeamAnalysis, Player, PlayerMatchStats, PlayerSeasonStats, Shot
from shared.registry import ModelNotTrained


def frame(db: Session, query: Executable, params: dict | None = None) -> pd.DataFrame:
    return pd.read_sql(query, db.connection(), params=params)


def get_match(db: Session, match_id: int) -> Match:
    match = db.get(Match, match_id)
    if match is None:
        raise NotFound("Match not found")
    return match


def shots_out(db: Session, condition) -> list[ShotOut]:
    """Shots with player names and, when our xG model is active, its estimate next to StatsBomb's."""
    rows = db.execute(
        select(Shot, Player.short_name).join(Player, Player.id == Shot.player_id).where(condition)
        .order_by(Shot.match_id, Shot.period, Shot.minute, Shot.second, Shot.id)
    ).all()
    own = _own_xg([shot for shot, _ in rows])
    return [
        ShotOut(
            id=s.id, team_id=s.team_id, player_id=s.player_id, player_name=name, minute=s.minute, second=s.second,
            period=s.period, x=s.x, y=s.y, xg=s.xg, model_xg=xg, outcome=s.outcome, is_goal=s.is_goal,
            body_part=s.body_part, shot_type=s.shot_type, play_pattern=s.play_pattern,
        )
        for (s, name), xg in zip(rows, own, strict=True)
    ]


def _own_xg(shots: Sequence[Shot]) -> list[float | None]:
    if not shots:
        return []
    columns = [c.key for c in Shot.__table__.columns]
    data = pd.DataFrame([{c: getattr(s, c) for c in columns} for s in shots])
    try:
        return [round(float(v), 4) for v in engine("ml_engine.prediction.xg", "model_xg")(data)]
    except ModelNotTrained:
        return [None] * len(shots)  # the contract: null until a model is active


_RATING_INPUT = """
    select s.*, p.position_group, m.date, m.competition_id from player_match_stats s
    join players p on p.id = s.player_id join matches m on m.id = s.match_id
"""


def ratings_for_match(db: Session, match_id: int) -> dict[tuple[int, int], float]:
    return _ratings(frame(db, text(f"{_RATING_INPUT} where s.match_id = :id"), {"id": match_id}))


def ratings_for_player(db: Session, player_id: int) -> dict[tuple[int, int], float]:
    return _ratings(frame(db, text(f"{_RATING_INPUT} where s.player_id = :id"), {"id": player_id}))


def _ratings(data: pd.DataFrame) -> dict[tuple[int, int], float]:
    if data.empty:
        return {}
    ratings = engine("ml_engine.prediction.rating", "match_ratings")(data)
    return {
        (int(player), int(match)): round(float(value), 2)
        for player, match, value in zip(data["player_id"], data["match_id"], ratings, strict=True) if pd.notna(value)
    }


def _team_stats(match: Match, side: str, ref, analysis: dict[int, MatchTeamAnalysis]) -> TeamMatchStats:
    def value(name: str):
        return getattr(match, f"{side}_{name}")

    team_id = value("team_id")
    extra = analysis.get(team_id)
    return TeamMatchStats(
        team=ref.teams[team_id],
        **{k: value(k) for k in ("goals", "shots", "shots_on_target", "corners", "fouls", "yellows", "reds",
                                 "xg", "possession")},
        **{k: getattr(extra, k) if extra else None
           for k in ("passes", "pass_accuracy", "pressures", "ppda", "formation", "pass_network", "touch_grid")},
    )


def match_detail(db: Session, match_id: int) -> MatchDetail:
    match, ref = get_match(db, match_id), reference(db)
    has_events = match.statsbomb_id is not None
    analysis = {a.team_id: a for a in db.scalars(
        select(MatchTeamAnalysis).where(MatchTeamAnalysis.match_id == match_id))} if has_events else {}
    return MatchDetail(
        **match_fields(ref, match), referee=match.referee, stadium=match.stadium,
        home=_team_stats(match, "home", ref, analysis), away=_team_stats(match, "away", ref, analysis),
        shots=shots_out(db, Shot.match_id == match_id) if has_events else [],
        players=_player_rows(db, match) if has_events else [],
    )


_PLAYER_ROW_STATS = (
    "goals", "assists", "shots", "xg", "xa", "key_passes", "passes", "passes_completed", "progressive_passes",
    "dribbles_completed", "tackles_won", "interceptions", "pressures", "touches",
)


def _player_rows(db: Session, match: Match) -> list[PlayerMatchRow]:
    season_row = and_(
        PlayerSeasonStats.player_id == PlayerMatchStats.player_id,
        PlayerSeasonStats.competition_id == match.competition_id, PlayerSeasonStats.season == match.season,
    )
    rows = db.execute(
        select(PlayerMatchStats, Player.short_name, PlayerSeasonStats.id)
        .join(Player, Player.id == PlayerMatchStats.player_id).outerjoin(PlayerSeasonStats, season_row)
        .where(PlayerMatchStats.match_id == match.id)
        .order_by(PlayerMatchStats.team_id, PlayerMatchStats.started.desc(), PlayerMatchStats.minutes.desc(),
                  Player.short_name)
    ).all()
    ratings = ratings_for_match(db, match.id)
    return [
        PlayerMatchRow(
            player_season_id=season_id, player_id=s.player_id, name=name, team_id=s.team_id, position=s.position,
            started=s.started, minutes=s.minutes, rating=ratings.get((s.player_id, match.id)),
            **{k: getattr(s, k) for k in _PLAYER_ROW_STATS},
        )
        for s, name, season_id in rows
    ]
