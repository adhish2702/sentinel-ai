"""Unusual player performances and unusual matches, found with Isolation Forests.

"Unusual" means statistically rare in this data and nothing more. Rows are compared with the same
position group (players) or with all matches of the event dataset (matches).
"""

from __future__ import annotations

import datetime as dt
import logging

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sqlalchemy import delete, insert

from ml_engine.data.events import position_group
from ml_engine.metrics_catalogue import ON_TARGET_XG_SCALE
from ml_engine.prediction.rating import match_ratings
from shared.config import get_settings
from shared.db import session_scope
from shared.db.models import Anomaly
from shared.registry import ModelNotTrained, new_version, register
from shared.tracking import tracked_run

log = logging.getLogger("sentinel.anomaly")

MIN_MINUTES = 45.0
KEEP_PLAYER_SHARE, KEEP_MATCH_SHARE = 0.01, 0.05
MAX_ROWS_PER_KIND = 400
SEED = 7

# key -> (label, is a high value good?). None = neither good nor bad.
PLAYER_FEATURES: dict[str, tuple[str, bool | None]] = {
    "goals": ("goals", True), "assists": ("assists", True), "shots": ("shots", True), "npxg": ("non-penalty xG", True),
    "xa": ("expected assists", True), "key_passes": ("key passes", True), "passes": ("passes", None),
    "passes_missed": ("misplaced passes", False), "progressive_passes": ("progressive passes", True),
    "progressive_carries": ("progressive carries", True), "crosses": ("crosses", None),
    "dribbles_completed": ("successful dribbles", True), "touches_in_box": ("touches in the box", True),
    "turnovers": ("turnovers", False), "tackles_won": ("tackles won", True), "interceptions": ("interceptions", True),
    "clearances": ("clearances", None), "blocks": ("blocks", None), "ball_recoveries": ("ball recoveries", True),
    "pressures": ("pressures", None), "aerials_won": ("aerial duels won", True),
    "fouls_committed": ("fouls committed", False), "fouls_won": ("fouls won", None),
}
KEEPER_FEATURES: dict[str, tuple[str, bool | None]] = {
    "saves": ("saves", True), "goals_conceded": ("goals conceded", False), "goals_prevented": ("goals prevented", True),
    "passes": ("passes", None), "passes_missed": ("misplaced passes", None), "long_balls": ("long passes", None),
    "ball_recoveries": ("ball recoveries", None), "touches": ("touches", None),
}
MATCH_FEATURES: dict[str, str] = {
    "goals": "goals", "goal_margin": "goals between the sides", "shots": "shots", "shots_on_target": "shots on target",
    "xg": "expected goals", "xg_gap": "expected goals between the sides", "finishing": "goals above expected",
    "corners": "corners", "fouls": "fouls", "yellows": "yellow cards", "reds": "red cards",
    "possession_gap": "points of possession between the sides",
}
DISCLAIMER = "Unusual means statistically rare in this dataset. It does not suggest wrongdoing of any kind."


class RobustScaler:
    """Median and interquartile range. Falls back to the standard deviation for mostly-zero columns."""

    def fit(self, frame: pd.DataFrame) -> RobustScaler:
        self.center = frame.median()
        spread = (frame.quantile(0.75) - frame.quantile(0.25)) / 1.349
        self.scale = spread.where(spread > 1e-9, frame.std(ddof=0)).replace(0, 1.0)
        return self

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        return ((frame - self.center) / self.scale).fillna(0.0)


def player_features(stats: pd.DataFrame) -> pd.DataFrame:
    """Counts of the match plus the derived ones, in the units shown to the user."""
    return stats.assign(
        passes_missed=stats["passes"] - stats["passes_completed"], turnovers=stats["dispossessed"] + stats["miscontrols"],
        goals_prevented=stats["xg_faced"] * ON_TARGET_XG_SCALE - (stats["shots_on_target_faced"] - stats["saves"]))


def match_features(matches: pd.DataFrame) -> pd.DataFrame:
    total = lambda stat: (matches[f"home_{stat}"] + matches[f"away_{stat}"]).astype(float)  # noqa: E731
    gap = lambda stat: (matches[f"home_{stat}"] - matches[f"away_{stat}"]).abs().astype(float)  # noqa: E731
    return pd.DataFrame({
        "goals": total("goals"), "goal_margin": gap("goals"), "shots": total("shots"),
        "shots_on_target": total("shots_on_target"), "xg": total("xg"), "xg_gap": gap("xg"),
        "finishing": total("goals") - total("xg"), "corners": total("corners"), "fouls": total("fouls"),
        "yellows": total("yellows"), "reds": total("reds"), "possession_gap": gap("possession"),
    }, index=matches.index)


def _spread(values: pd.DataFrame) -> pd.DataFrame:
    """Variance-stabilising square root (Anscombe) for skewed counts, mirrored for negative values."""
    return np.sign(values).where(values != 0, 1.0) * np.sqrt(values.abs() + 0.375)


def fit_forest(values: pd.DataFrame) -> dict:
    scaler = RobustScaler().fit(_spread(values))
    forest = IsolationForest(n_estimators=300, max_samples=min(512, len(values)), n_jobs=6, random_state=SEED)
    forest.fit(scaler.transform(_spread(values)).to_numpy())
    return {"scaler": scaler, "forest": forest, "features": list(values.columns), "typical": values.mean()}


def score_forest(parts: dict, values: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    """``(score, robust z)``. The score is the Isolation Forest one: 0.5 is ordinary, 1 is extreme."""
    z = parts["scaler"].transform(_spread(values[parts["features"]]))
    return pd.Series(-parts["forest"].score_samples(z.to_numpy()), index=values.index), z


def _drivers(values: pd.Series, typical: pd.Series, z: pd.Series, labels: dict[str, str], count: int = 4) -> list[dict]:
    order = z.abs().sort_values(ascending=False).index[:count]
    return [{"feature": f, "label": labels[f], "value": round(float(values[f]), 2), "typical": round(float(typical[f]), 2),
             "z": round(float(np.clip(z[f], -99, 99)), 1)} for f in order if abs(z[f]) >= 1]


def _number(value: float) -> str:
    return f"{value:.0f}" if abs(value - round(value)) < 0.005 else f"{value:.1f}" if abs(value) >= 1 else f"{value:.2f}"


_SINGULAR = {"goals": "goal", "assists": "assist", "shots": "shot", "passes": "pass", "crosses": "cross",
             "dribbles": "dribble", "touches": "touch", "turnovers": "turnover", "tackles": "tackle",
             "interceptions": "interception", "clearances": "clearance", "blocks": "block", "recoveries": "recovery",
             "pressures": "pressure", "duels": "duel", "fouls": "foul", "saves": "save", "cards": "card", "corners": "corner",
             "carries": "carry"}


def _counted(value: float, label: str) -> str:
    words = [_SINGULAR.get(w, w) for w in label.split()] if value == 1 else label.split()
    return f"{_number(value)} {' '.join(words)}"


def _phrase(drivers: list[dict]) -> str:
    parts = [f"{_counted(d['value'], d['label'])} (typical {_number(d['typical'])})" for d in drivers[:3]]
    return ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else "a rare mix of ordinary numbers"


def _day(value) -> str:
    day = value if isinstance(value, dt.date) else pd.Timestamp(value).date()
    return f"{day.day} {day:%B %Y}"


# --------------------------------------------------------------------------- player matches ---
def player_direction(row: pd.Series, rating: float, drivers: list[dict]) -> str:
    """Label from data checks first, then from the match rating, if the unusual numbers point the same way."""
    keeper = row["group"] == "GK"
    better = {k: v[1] for k, v in _feature_table(row["group"]).items()}
    lean = sum((1 if better[d["feature"]] else -1) * np.sign(d["z"]) for d in drivers[:3]
               if better.get(d["feature"]) is not None)
    if (not keeper and row["touches"] < 8) or row["shots_on_target"] > row["shots"] or row["passes_completed"] > row["passes"]:
        return "data_quality"
    if rating >= 7.5 and lean > 0:
        return "exceptional"
    return "poor" if rating <= 5.6 and lean < 0 else "unusual_profile"


_VERDICT = {"exceptional": "An exceptional performance", "poor": "A difficult match",
            "unusual_profile": "A rare statistical profile, neither clearly good nor bad",
            "data_quality": "The recorded numbers look incomplete, so check the source before using them"}


def _player_summary(row: pd.Series, drivers: list[dict], direction: str, rating: float) -> str:
    place = "at home to" if row["is_home"] else "away to"
    verdict = _VERDICT[direction] + ("" if direction == "data_quality" else f" (match rating {rating:.1f})")
    return (f"{row['name']} for {row['team']} {place} {row['opponent']} on {_day(row['date'])}: {_phrase(drivers)} "
            f"in {row['minutes']:.0f} minutes. {verdict}.")


def prepare_player_rows(stats: pd.DataFrame, names: pd.Series, matches: pd.DataFrame) -> pd.DataFrame:
    """Rows with enough minutes, joined with the names and fixture needed for the summaries."""
    rows = player_features(stats[stats["minutes"] >= MIN_MINUTES]).reset_index(drop=True)
    rows["group"] = rows["position"].map(position_group)
    fixtures = matches.set_index("id").loc[rows["match_id"]].reset_index(drop=True)
    rows["is_home"] = rows["team_id"] == fixtures["home_team_id"]
    rows["team"] = fixtures["home_team"].where(rows["is_home"], fixtures["away_team"])
    rows["opponent"] = fixtures["away_team"].where(rows["is_home"], fixtures["home_team"])
    rows["date"] = fixtures["date"]
    rows["name"] = rows["player_id"].map(names).fillna("Unknown player")
    rows["rating"] = match_ratings(rows)
    return rows


def _feature_table(group: str) -> dict[str, tuple[str, bool | None]]:
    return KEEPER_FEATURES if group == "GK" else PLAYER_FEATURES


def detect_player_matches(rows: pd.DataFrame, version: str) -> tuple[dict, list[dict], dict]:
    """Fit one forest per position group and keep the rarest 1% of each."""
    bundle, found, report = {}, [], {}
    for group, members in rows.groupby("group"):
        table = _feature_table(group)
        labels = {k: v[0] for k, v in table.items()}
        values = members[list(table)].astype(float)
        parts = bundle[group] = fit_forest(values)
        score, z = score_forest(parts, values)
        keep = score.nlargest(max(3, round(KEEP_PLAYER_SHARE * len(members)))).index
        report[group] = {"rows": len(members), "kept": len(keep), "cut_off": round(float(score[keep].min()), 4)}
        for i in keep:
            drivers = _drivers(values.loc[i], parts["typical"], z.loc[i], labels)
            found.append(_player_record(members.loc[i], float(score[i]), drivers, "isolation_forest", version))
    found.sort(key=lambda r: -r["score"])
    return bundle, found[:MAX_ROWS_PER_KIND], report


def _player_record(row: pd.Series, score: float, drivers: list[dict], method: str, version: str) -> dict:
    direction = player_direction(row, row["rating"], drivers)
    return {"entity_kind": "player_match", "player_id": int(row["player_id"]), "match_id": int(row["match_id"]),
            "method": method, "score": round(float(np.clip(score, 0, 1)), 4), "direction": direction, "drivers": drivers,
            "summary": _player_summary(row, drivers, direction, row["rating"]), "model_version": version}


def _autoencoder_records(rows: pd.DataFrame, version: str) -> list[dict]:
    """The same rows judged by the deep autoencoder, when that model is trained."""
    try:
        from deep_learning.autoencoders.detect import score_player_matches

        scored = score_player_matches(rows)
    except (ImportError, ModelNotTrained):
        log.info("player_autoencoder is not trained yet: only the Isolation Forest is used")
        return []
    scored = scored.reindex(rows.index)
    share = scored["score"].groupby(rows["group"]).rank(pct=True, ascending=False)
    keep = share[share <= KEEP_PLAYER_SHARE].index
    records = [_player_record(rows.loc[i], float(scored.at[i, "score"]), list(scored.at[i, "drivers"]), "autoencoder", version)
               for i in keep]
    return sorted(records, key=lambda r: -r["score"])[:MAX_ROWS_PER_KIND]


# --------------------------------------------------------------------------------- matches ---
def match_direction(values: pd.Series, z: pd.Series, row: pd.Series) -> str:
    if any(row[f"{side}_shots_on_target"] > row[f"{side}_shots"] for side in ("home", "away")) or values["shots"] < 4:
        return "data_quality"
    strongest = z.abs().sort_values(ascending=False).index[:3]
    attacking = {"goals", "goal_margin", "shots", "shots_on_target", "xg", "xg_gap", "finishing"}
    if sum(f in attacking and z[f] > 0 for f in strongest) >= 2:
        return "exceptional"
    return "unusual_profile"


_MATCH_VERDICT = {"exceptional": "Attacking output far above a normal match.",
                  "unusual_profile": "A rare combination of numbers for one match.",
                  "data_quality": "The recorded numbers look incomplete, so check the source before using them."}


def detect_matches(matches: pd.DataFrame, version: str) -> tuple[dict, list[dict], dict]:
    """Matches with event data only: the other seasons have results but no shots, fouls or cards."""
    rich = matches[matches["statsbomb_id"].notna() & matches["home_shots"].notna()].reset_index(drop=True)
    values = match_features(rich)
    parts = fit_forest(values)
    score, z = score_forest(parts, values)
    keep = score.nlargest(min(MAX_ROWS_PER_KIND, max(3, round(KEEP_MATCH_SHARE * len(rich))))).index
    found = []
    for i in keep:
        row = rich.loc[i]
        drivers = _drivers(values.loc[i], parts["typical"], z.loc[i], MATCH_FEATURES)
        direction = match_direction(values.loc[i], z.loc[i], row)
        found.append({
            "entity_kind": "match", "player_id": None, "match_id": int(row["id"]), "method": "isolation_forest",
            "score": round(float(score[i]), 4), "direction": direction, "drivers": drivers, "model_version": version,
            "summary": f"{row['home_team']} {row['home_goals']:.0f}-{row['away_goals']:.0f} {row['away_team']} on "
                       f"{_day(row['date'])}: {_phrase(drivers)}. {_MATCH_VERDICT[direction]}"})
    return parts, found, {"rows": len(rich), "kept": len(keep), "cut_off": round(float(score[keep].min()), 4)}


# ------------------------------------------------------------------------------------- run ---
def write_anomalies(records: list[dict]) -> None:
    """Replace the rows this module owns: both kinds, for the methods present in ``records``."""
    with session_scope() as session:
        for kind, method in {(r["entity_kind"], r["method"]) for r in records}:
            session.execute(delete(Anomaly).where(Anomaly.entity_kind == kind, Anomaly.method == method))
        session.execute(insert(Anomaly), records)


def run() -> list[int]:
    """Fit both detectors on the stored data, write ``anomalies`` and register the models."""
    folder = get_settings().processed_dir
    stats = pd.read_parquet(folder / "player_match_stats.parquet")
    matches = pd.read_parquet(folder / "matches.parquet")
    people = pd.read_parquet(folder / "player_season_stats.parquet", columns=["player_id", "short_name"])
    names = people.drop_duplicates("player_id").set_index("player_id")["short_name"]
    version = new_version()
    params = {"trees": 300, "max_samples": 512, "min_minutes": MIN_MINUTES, "kept_share_players": KEEP_PLAYER_SHARE,
              "kept_share_matches": KEEP_MATCH_SHARE}

    with tracked_run(f"player_anomaly-{version}", model="player_anomaly") as run_players:
        rows = prepare_player_rows(stats, names, matches)
        bundle, players, player_report = detect_player_matches(rows, version)
        deep = _autoencoder_records(rows, version)
        directions = pd.Series([r["direction"] for r in players]).value_counts().to_dict()
        metrics = {"rows_scored": len(rows), "kept": len(players), "kept_autoencoder": len(deep)}
        report = {"groups": player_report, "directions": directions, "disclaimer": DISCLAIMER, "notes": [
            "One forest per position group on player matches of at least 45 minutes.",
            "There are no labels for 'anomalous', so accuracy cannot be measured. The rarest 1% of each group is kept."]}
        run_players.params(params)
        run_players.metrics(metrics)
        run_players.report(report)
        player_model = register(name="player_anomaly", version=version, algorithm="isolation_forest", task="anomaly_detection",
                                metrics=metrics, params=params, report=report, bundle=bundle, mlflow_run_id=run_players.run_id)
    with tracked_run(f"match_anomaly-{version}", model="match_anomaly") as run_matches:
        parts, unusual, match_report = detect_matches(matches, version)
        directions = pd.Series([r["direction"] for r in unusual]).value_counts().to_dict()
        metrics = {"rows_scored": match_report["rows"], "kept": len(unusual)}
        report = {**match_report, "directions": directions, "disclaimer": DISCLAIMER, "notes": [
            f"Based on the {match_report['rows']:,} matches of 2015/16 with event data. Other seasons have results only.",
            "There are no labels for 'anomalous', so accuracy cannot be measured. The rarest 5% is kept."]}
        run_matches.params(params)
        run_matches.metrics(metrics)
        run_matches.report(report)
        match_model = register(name="match_anomaly", version=version, algorithm="isolation_forest", task="anomaly_detection",
                               metrics=metrics, params=params, report=report, bundle=parts, mlflow_run_id=run_matches.run_id)
    write_anomalies([*players, *deep, *unusual])
    log.info("anomalies: %s player matches, %s from the autoencoder, %s matches", len(players), len(deep), len(unusual))
    return [player_model, match_model]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
