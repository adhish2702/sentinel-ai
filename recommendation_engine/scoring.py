"""Pure functions: percentiles, component scores, performance score and the hidden value index."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml_engine.metrics_catalogue import METRIC_BY_KEY, METRIC_KEYS
from recommendation_engine.config import (
    COMPONENTS,
    EXPOSURE_WEIGHTS,
    GROUP_NAMES,
    HEADLINE_METRICS,
    MIN_MINUTES,
    ROLE_WEIGHTS,
    role_of,
)

NOT_A_PRICE = "This index compares output with exposure. It is not a market value: the platform has no price data."


def percentile_against(reference: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Share of ``reference`` below each value, ties counted half, 0-100. Nulls stay null."""
    ordered = np.sort(reference[~np.isnan(reference)])
    values = np.asarray(values, dtype=float)
    if not len(ordered):
        return np.full(len(values), np.nan)
    below, upto = np.searchsorted(ordered, values, "left"), np.searchsorted(ordered, values, "right")
    return np.where(np.isnan(values), np.nan, 100 * (below + upto) / 2 / len(ordered))


def percentile_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Percentile of every metric against players of the same position group with enough minutes.

    100 is always the good end: metrics where lower is better are turned round.
    """
    out = pd.DataFrame(np.nan, index=frame.index, columns=METRIC_KEYS)
    enough = frame["minutes"] >= MIN_MINUTES
    for group in frame["position_group"].unique():
        rows = frame["position_group"] == group
        for key in METRIC_KEYS:
            values = percentile_against(frame.loc[rows & enough, key].to_numpy(float), frame.loc[rows, key].to_numpy(float))
            out.loc[rows, key] = values if METRIC_BY_KEY[key].higher_is_better else 100 - values
    return out


def component_scores(percentiles: pd.DataFrame, exclude: set[str] | frozenset = frozenset()) -> pd.DataFrame:
    """0-100 per component. A null metric is left out and the other weights are scaled up."""
    out = {}
    for key, (_, weights) in COMPONENTS.items():
        kept = {m: w for m, w in weights.items() if m not in exclude}
        if not kept:
            out[key] = pd.Series(np.nan, index=percentiles.index)
            continue
        values, w = percentiles[list(kept)], pd.Series(kept)
        available = values.notna().mul(w, axis=1).sum(axis=1)
        out[key] = values.mul(w, axis=1).sum(axis=1).where(available > 0) / available.where(available > 0)
    return pd.DataFrame(out)


def weighted_score(components: pd.DataFrame, roles: pd.Series) -> pd.Series:
    weights = pd.DataFrame([ROLE_WEIGHTS[r] for r in roles], index=roles.index).reindex(columns=components.columns).fillna(0.0)
    weights = weights.where(components.notna(), 0.0)
    return (components.fillna(0.0) * weights).sum(axis=1) / weights.sum(axis=1)


def performance(frame: pd.DataFrame, percentiles: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    """``(score 0-100, component scores)`` for every row."""
    components = component_scores(percentiles)
    return weighted_score(components, frame["position"].map(role_of)), components


def team_strength(matches: pd.DataFrame) -> pd.Series:
    """Percentile of points per match inside each league season, indexed by (team, league, season)."""
    home = matches[["competition_id", "season", "home_team_id", "home_goals", "away_goals"]]
    away = matches[["competition_id", "season", "away_team_id", "away_goals", "home_goals"]]
    columns = ["competition_id", "season", "team_id", "scored", "conceded"]
    rows = pd.concat([home.set_axis(columns, axis=1), away.set_axis(columns, axis=1)])
    rows["points"] = np.where(rows["scored"] > rows["conceded"], 3, np.where(rows["scored"] == rows["conceded"], 1, 0))
    table = rows.groupby(["team_id", "competition_id", "season"])["points"].mean()
    return 100 * (table.groupby(level=["competition_id", "season"]).rank() - 0.5) / table.groupby(
        level=["competition_id", "season"]).transform("size")


def hidden_value(frame: pd.DataFrame, percentiles: pd.DataFrame, strength: pd.Series) -> pd.DataFrame:
    """Index and its parts for players with enough minutes. ``strength`` comes from ``team_strength``."""
    players = frame[frame["minutes"] >= MIN_MINUTES]
    pct = percentiles.loc[players.index]
    group = players["position_group"]
    within = lambda s: s.groupby(group).rank(pct=True) * 100 - 50 / s.groupby(group).transform("size")  # noqa: E731

    out = pd.DataFrame(index=players.index)
    underlying = weighted_score(component_scores(pct, exclude=HEADLINE_METRICS), players["position"].map(role_of))
    out["underlying"] = within(underlying)
    keys = list(zip(players["team_id"], players["competition_id"], players["season"], strict=True))
    out["team_strength"] = strength.reindex(pd.MultiIndex.from_tuples(keys)).to_numpy()
    out["minutes"] = within(players["minutes"])
    keeper = group == "GK"
    contributions = players["np_goals_p90"] + players["assists_p90"]
    # for goalkeepers the headline number is goals conceded; the finishing gap does not apply (neutral)
    out["headline"] = within(contributions.where(~keeper, -players["goals_conceded_p90"]))
    gap = contributions - players["npxg_p90"] - players["xa_p90"]
    out["overperformance"] = within(gap.where(~keeper))
    out["contributions_p90"], out["expected_p90"] = contributions, players["npxg_p90"] + players["xa_p90"]
    out["exposure"] = sum(out[k].fillna(50.0) * w for k, w in EXPOSURE_WEIGHTS.items())
    out["index"] = np.sqrt(out["underlying"] * (100 - out["exposure"])).round(1)
    return out


def hidden_value_reasons(row: pd.Series, player: pd.Series) -> list[str]:
    """Plain sentences behind an index, each with the number it rests on."""
    names = GROUP_NAMES[player["position_group"]]
    reasons = [f"Underlying output is better than {min(99, row['underlying']):.0f}% of {names} in the data."]
    if row["team_strength"] <= 50:
        reasons.append(f"{player['team']} finished in the lower half of the table, which draws less attention.")
    elif row["team_strength"] >= 75:
        reasons.append(f"{player['team']} was one of the strongest sides in the league, which lowers the index.")
    if player["position_group"] == "GK":
        reasons.append(f"Conceded {player['goals_conceded_p90']:.2f} goals per 90 but prevented "
                       f"{player['goals_prevented_p90']:+.2f} per 90 against expectation.")
    else:
        actual, expected = row["contributions_p90"], row["expected_p90"]
        if expected - actual > 0.05:
            reasons.append(f"Goals and assists ({actual:.2f} per 90) trail the chances behind them ({expected:.2f} xG plus xA).")
        elif row["headline"] <= 50:
            reasons.append(f"Headline numbers are modest: {actual:.2f} non-penalty goals and assists per 90.")
        elif actual - expected > 0.10:
            reasons.append(f"Goals and assists ({actual:.2f} per 90) run ahead of the chances behind them "
                           f"({expected:.2f}), which lowers the index.")
    if row["minutes"] <= 40:
        reasons.append(f"Played {player['minutes']:,.0f} minutes, fewer than most regulars.")
    return [*reasons, NOT_A_PRICE]


def rank(frame: pd.DataFrame, percentiles: pd.DataFrame, weights: dict[str, float], limit: int) -> list[dict]:
    """Rank rows by weighted percentiles.

    score = sum(|w| * p) / sum(|w|), with p the percentile for a positive weight and 100 minus the
    percentile for a negative one. A null metric is left out and the player's other weights scale up.
    """
    unknown = [k for k in weights if k not in METRIC_BY_KEY]
    if unknown:
        raise ValueError(f"Unknown metric: {', '.join(sorted(unknown))}")
    active = {k: float(w) for k, w in weights.items() if w != 0}
    if not active:
        raise ValueError("Give at least one metric a weight other than zero")
    size = pd.Series({k: abs(w) for k, w in active.items()})
    raw = percentiles.loc[frame.index, list(active)]
    points = raw.copy()
    for key, weight in active.items():
        if weight < 0:
            points[key] = 100 - points[key]
    available = points.notna().mul(size, axis=1).sum(axis=1)
    contributions = points.mul(size, axis=1).div(available.where(available > 0), axis=0)
    # someone with fewer than half of the requested weights measured cannot be compared fairly
    score = contributions.sum(axis=1).where(available >= size.sum() / 2)
    order = score.dropna().sort_values(ascending=False, kind="stable").index[:limit]
    return [{"id": int(i), "rank": position, "score": round(float(score[i]), 1), "contributions": sorted((
        {"metric": k, "label": METRIC_BY_KEY[k].label,
         "percentile": None if np.isnan(raw.at[i, k]) else round(float(raw.at[i, k]), 1), "weight": active[k],
         "contribution": 0.0 if np.isnan(contributions.at[i, k]) else round(float(contributions.at[i, k]), 2)}
        for k in active), key=lambda c: -c["contribution"])} for position, i in enumerate(order, 1)]
