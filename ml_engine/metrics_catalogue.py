"""Single source of truth for player metrics: keys, labels, groups, units and how they are computed.

``metric_frame`` turns counting stats (one row per player season, or per player match) into the
per-90 and percentage columns named here. Percentages are null when there were too few attempts to
mean anything; per-90 values are null when the player has no recorded minutes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

GROUPS = ("Attacking", "Creation", "Progression", "Possession", "Defending", "Goalkeeping")

# StatsBomb publishes the chance quality before the ball is struck. Shots that end up on target score
# more often than that, so keeper expectations are scaled by the ratio of goals to pre-shot xG over
# every on-target shot of the four 2015/16 leagues (3,869 goals). It makes "goals prevented" average zero.
ON_TARGET_XG_SCALE = 1.915


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    group: str
    unit: str  # per90 | percent | total
    description: str
    higher_is_better: bool = True
    compute: Callable[[pd.DataFrame], pd.Series] = field(repr=False, compare=False, default=None)

    def to_dict(self) -> dict:
        """The fields of ``api.MetricInfo``."""
        out = asdict(self)
        out.pop("compute")
        return out


def _per90(*columns: str) -> Callable[[pd.DataFrame], pd.Series]:
    def compute(frame: pd.DataFrame) -> pd.Series:
        minutes = frame["minutes"].astype(float)
        total = sum(frame[c].astype(float) for c in columns)
        return (total * 90 / minutes.where(minutes > 0)).astype(float)

    return compute


def _share(numerator: str, denominator: Callable[[pd.DataFrame], pd.Series] | str, minimum: float):
    def compute(frame: pd.DataFrame) -> pd.Series:
        bottom = frame[denominator] if isinstance(denominator, str) else denominator(frame)
        bottom = bottom.astype(float)
        return (100 * frame[numerator].astype(float) / bottom.where(bottom >= minimum)).astype(float)

    return compute


def _aerial_duels(frame: pd.DataFrame) -> pd.Series:
    return frame["aerials_won"] + frame["aerials_lost"]


def _goals_prevented(frame: pd.DataFrame) -> pd.Series:
    """Expected minus actual goals from on-target shots. Own goals are not held against the keeper."""
    minutes = frame["minutes"].astype(float)
    conceded = frame["shots_on_target_faced"] - frame["saves"]
    return ((frame["xg_faced"] * ON_TARGET_XG_SCALE - conceded) * 90 / minutes.where(minutes > 0)).astype(float)


METRICS: list[Metric] = [
    # ---- attacking
    Metric("np_goals_p90", "Non-penalty goals", "Attacking", "per90",
           "Goals excluding penalties, per 90 minutes.", compute=_per90("np_goals")),
    Metric("npxg_p90", "Non-penalty xG", "Attacking", "per90",
           "Expected goals from shots excluding penalties, per 90 minutes.", compute=_per90("npxg")),
    Metric("shots_p90", "Shots", "Attacking", "per90", "Shots taken per 90 minutes.", compute=_per90("shots")),
    Metric("shot_accuracy_pct", "Shot accuracy", "Attacking", "percent",
           "Share of shots on target. Needs at least 10 shots.", compute=_share("shots_on_target", "shots", 10)),
    Metric("xg_per_shot_pct", "Chance quality", "Attacking", "percent",
           "Average chance of scoring per shot, from xG. Needs at least 10 shots.", compute=_share("xg", "shots", 10)),
    Metric("touches_in_box_p90", "Touches in the box", "Attacking", "per90",
           "Touches in the opposition penalty area per 90 minutes.", compute=_per90("touches_in_box")),
    # ---- creation
    Metric("assists_p90", "Assists", "Creation", "per90", "Assists per 90 minutes.", compute=_per90("assists")),
    Metric("xa_p90", "Expected assists", "Creation", "per90",
           "xG of the shots created by the player's passes, per 90 minutes.", compute=_per90("xa")),
    Metric("key_passes_p90", "Key passes", "Creation", "per90",
           "Passes that led directly to a shot, per 90 minutes.", compute=_per90("key_passes")),
    Metric("passes_into_box_p90", "Passes into the box", "Creation", "per90",
           "Completed passes into the penalty area per 90 minutes.", compute=_per90("passes_into_box")),
    Metric("through_balls_p90", "Through balls", "Creation", "per90",
           "Completed through balls per 90 minutes.", compute=_per90("through_balls")),
    Metric("crosses_p90", "Crosses", "Creation", "per90",
           "Crosses attempted per 90 minutes.", compute=_per90("crosses")),
    # ---- progression
    Metric("progressive_passes_p90", "Progressive passes", "Progression", "per90",
           "Completed passes that move the ball at least 25% closer to goal, per 90 minutes.",
           compute=_per90("progressive_passes")),
    Metric("progressive_carries_p90", "Progressive carries", "Progression", "per90",
           "Runs with the ball that take it at least 25% closer to goal, per 90 minutes.",
           compute=_per90("progressive_carries")),
    Metric("passes_final_third_p90", "Passes into the final third", "Progression", "per90",
           "Completed passes into the final third per 90 minutes.", compute=_per90("passes_final_third")),
    Metric("dribbles_completed_p90", "Successful dribbles", "Progression", "per90",
           "Opponents beaten with the ball per 90 minutes.", compute=_per90("dribbles_completed")),
    Metric("dribble_success_pct", "Dribble success", "Progression", "percent",
           "Share of dribbles completed. Needs at least 10 attempts.",
           compute=_share("dribbles_completed", "dribbles", 10)),
    # ---- possession
    Metric("passes_p90", "Passes", "Possession", "per90",
           "Passes attempted per 90 minutes. Depends on how much of the ball the team has.",
           compute=_per90("passes")),
    Metric("pass_accuracy_pct", "Pass accuracy", "Possession", "percent",
           "Share of passes completed. Needs at least 50 passes.",
           compute=_share("passes_completed", "passes", 50)),
    Metric("long_balls_p90", "Long passes", "Possession", "per90",
           "Passes of 35 yards or more attempted per 90 minutes.", compute=_per90("long_balls")),
    Metric("long_ball_accuracy_pct", "Long pass accuracy", "Possession", "percent",
           "Share of long passes completed. Needs at least 20 attempts.",
           compute=_share("long_balls_completed", "long_balls", 20)),
    Metric("turnovers_p90", "Turnovers", "Possession", "per90",
           "Times dispossessed plus failed controls per 90 minutes. Lower is better.",
           higher_is_better=False, compute=_per90("dispossessed", "miscontrols")),
    Metric("fouls_won_p90", "Fouls won", "Possession", "per90",
           "Fouls suffered per 90 minutes.", compute=_per90("fouls_won")),
    # ---- defending
    Metric("tackles_won_p90", "Tackles won", "Defending", "per90",
           "Tackles that won the ball per 90 minutes.", compute=_per90("tackles_won")),
    Metric("tackle_success_pct", "Tackle success", "Defending", "percent",
           "Share of tackles won. Needs at least 10 tackles.", compute=_share("tackles_won", "tackles", 10)),
    Metric("interceptions_p90", "Interceptions", "Defending", "per90",
           "Interceptions per 90 minutes.", compute=_per90("interceptions")),
    Metric("blocks_p90", "Blocks", "Defending", "per90",
           "Shots, passes and crosses blocked per 90 minutes.", compute=_per90("blocks")),
    Metric("clearances_p90", "Clearances", "Defending", "per90",
           "Clearances per 90 minutes. Teams under pressure make more.", compute=_per90("clearances")),
    Metric("ball_recoveries_p90", "Ball recoveries", "Defending", "per90",
           "Loose balls won back per 90 minutes.", compute=_per90("ball_recoveries")),
    Metric("pressures_p90", "Pressures", "Defending", "per90",
           "Times the player closed down an opponent on the ball, per 90 minutes.", compute=_per90("pressures")),
    Metric("counterpressures_p90", "Counterpressures", "Defending", "per90",
           "Pressures within five seconds of losing the ball, per 90 minutes.",
           compute=_per90("counterpressures")),
    Metric("aerials_won_p90", "Aerial duels won", "Defending", "per90",
           "Headed duels won per 90 minutes.", compute=_per90("aerials_won")),
    Metric("aerial_win_pct", "Aerial success", "Defending", "percent",
           "Share of aerial duels won. Needs at least 10 duels.",
           compute=_share("aerials_won", _aerial_duels, 10)),
    Metric("fouls_committed_p90", "Fouls committed", "Defending", "per90",
           "Fouls committed per 90 minutes. Lower is better.",
           higher_is_better=False, compute=_per90("fouls_committed")),
    # ---- goalkeeping
    Metric("saves_p90", "Saves", "Goalkeeping", "per90",
           "Saves per 90 minutes. Busy goalkeepers make more.", compute=_per90("saves")),
    Metric("save_pct", "Save percentage", "Goalkeeping", "percent",
           "Share of on-target shots saved. Needs at least 20 shots faced.",
           compute=_share("saves", "shots_on_target_faced", 20)),
    Metric("goals_prevented_p90", "Goals prevented", "Goalkeeping", "per90",
           "Goals an average goalkeeper would concede from the same on-target shots, minus goals conceded, "
           "per 90 minutes. Based on chance quality before the shot, so placement is not credited.",
           compute=_goals_prevented),
    Metric("goals_conceded_p90", "Goals conceded", "Goalkeeping", "per90",
           "Goals conceded per 90 minutes, own goals included. Lower is better.",
           higher_is_better=False, compute=_per90("goals_conceded")),
]

METRIC_BY_KEY: dict[str, Metric] = {m.key: m for m in METRICS}
METRIC_KEYS: list[str] = [m.key for m in METRICS]
GOALKEEPING_KEYS: list[str] = [m.key for m in METRICS if m.group == "Goalkeeping"]


def metric_frame(season_stats: pd.DataFrame) -> pd.DataFrame:
    """Return ``season_stats`` indexed by ``id`` (when present) with every catalogue column added.

    Goalkeeping metrics are null for outfield players when ``position_group`` is available, so an
    outfield player never appears to have a goalkeeping record of zero.
    """
    frame = season_stats.copy()
    if "id" in frame.columns:
        frame = frame.set_index("id", drop=False)
        frame.index.name = None
    computed = pd.DataFrame({m.key: m.compute(frame) for m in METRICS}, index=frame.index)
    if "position_group" in frame.columns:
        computed.loc[(frame["position_group"] != "GK").to_numpy(), GOALKEEPING_KEYS] = np.nan
    return pd.concat([frame.drop(columns=[c for c in METRIC_KEYS if c in frame.columns]), computed], axis=1)
