"""Predict and explain a league fixture with the active match outcome models."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from ml_engine.evaluation.metrics import CLASSES, RESULT_CODES, whole_percentages
from ml_engine.explainability.shap_tools import ShapExplainer
from ml_engine.feature_engineering.match_features import FEATURE_BY_KEY, FEATURE_KEYS, NEUTRAL_REST_DAYS
from ml_engine.feature_engineering.state import ServingState, current_state, refresh
from ml_engine.prediction.scorelines import expected_goals, reconcile, score_matrix, top_scorelines
from ml_engine.training.estimators import CANDIDATE_BY_KEY
from shared.registry import ModelNotTrained, active_version, artifact_path, load_active

BANDS = (("low", 0.0, 0.10), ("moderate", 0.10, 0.30), ("high", 0.30, 1.01))  # by probability margin
LIME_SAMPLES = 2500
SHOWN_FEATURES = 15
FEW_MATCHES = 20


@dataclass
class _Serving:
    """What one model version needs at prediction time, built once per process."""

    version: str
    bundle: dict
    hit_rates: dict[str, tuple[float, int]]
    explainers: dict = field(default_factory=dict)


_lock = threading.Lock()
_serving: _Serving | None = None


def _load() -> _Serving:
    global _serving
    row, bundle = load_active("match_outcome")
    with _lock:
        if _serving is None or _serving.version != row.version:
            for model in bundle["models"].values():
                final = model.estimator[-1]
                if "n_jobs" in final.get_params():
                    final.set_params(n_jobs=1)  # one row at a time: starting threads costs more than it saves
            from ml_engine.training.match_outcome import TEST_PREDICTIONS_FILE

            stored = pd.read_parquet(artifact_path(row).parent / TEST_PREDICTIONS_FILE)
            p = stored[["p_home", "p_draw", "p_away"]].to_numpy()
            ranked = np.sort(p, axis=1)
            margin, right = ranked[:, 2] - ranked[:, 1], p.argmax(axis=1) == stored["result"].map(RESULT_CODES).to_numpy()
            rates = {name: (float(right[mask].mean()), int(mask.sum()))
                     for name, low, high in BANDS if (mask := (margin >= low) & (margin < high)).any()}
            _serving = _Serving(row.version, bundle, rates)
        return _serving


@dataclass
class _Fixture:
    state: ServingState
    home_id: int
    away_id: int
    competition_id: int
    season: str
    frame: pd.DataFrame  # one row of raw model inputs
    warnings: list[str]

    @property
    def home(self) -> str:
        return self.state.teams[self.home_id]["name"]

    @property
    def away(self) -> str:
        return self.state.teams[self.away_id]["name"]


def _fixture(home_team_id: int, away_team_id: int, competition_id: int | None) -> _Fixture:
    state, home_id, away_id = current_state(), int(home_team_id), int(away_team_id)
    for team_id in (home_id, away_id):
        if team_id not in state.teams:
            raise ValueError(f"Unknown team id {team_id}")
    if home_id == away_id:
        raise ValueError("Choose two different teams")
    home, away = state.teams[home_id], state.teams[away_id]
    if home["country"] != away["country"]:
        raise ValueError(f"{home['name']} ({home['country']}) and {away['name']} ({away['country']}) play in different "
                         "countries. The model is built on league matches and cannot compare leagues.")
    if competition_id is None:
        known = state.history.teams.get(home_id) or state.history.teams.get(away_id)
        competition_id = known.competition_id if known else next(
            (i for i, c in state.competitions.items() if c["country"] == home["country"]), None)
    if competition_id not in state.competitions:
        raise ValueError(f"Unknown competition id {competition_id}")
    league = state.competitions[competition_id]
    if league["country"] != home["country"]:
        raise ValueError(f"{home['name']} and {away['name']} do not play in {league['name']}")
    year = state.latest_year(competition_id)
    if year is None:
        raise ValueError(f"There are no results for {league['name']} yet")

    season, warnings = f"{year}/{year + 1}", []
    for team_id in (home_id, away_id):
        name, team = state.teams[team_id]["name"], state.history.teams.get(team_id)
        if team is None:
            warnings.append(f"{name} has no matches in the data. The prediction uses the typical level of a promoted side.")
        elif team.year < year:
            warnings.append(f"{name} last played in this league in {team.year}/{(team.year + 1) % 100:02d}. Its rating is "
                            "carried over and pulled towards the level of a promoted side.")
        elif len(team.elo_log) < FEW_MATCHES:
            warnings.append(f"{name} has only {len(team.elo_log)} league matches in the data, so its rating is uncertain.")
        elif team.played < 5:
            warnings.append(f"{name} has played {team.played} league matches this season, so form comes mostly from last season.")
    values = state.history.features_for(home_id, away_id, competition_id, season, None)
    return _Fixture(state, home_id, away_id, competition_id, season, pd.DataFrame([values], columns=FEATURE_KEYS), warnings)


def _sequence_model(home_id: int, away_id: int) -> dict | None:
    """The deep sequence model, when it is trained. Built by the deep learning package."""
    try:
        active_version("form_sequence")  # first: importing torch takes over ten seconds, for nothing without a model
        from deep_learning.lstm.predict import sequence_probabilities

        p = sequence_probabilities(home_id, away_id)
    except (ImportError, ModelNotTrained):
        return None
    return {"algorithm": "form_sequence", "label": "Deep sequence model", "is_active": False,
            **{k: float(p[k]) for k in CLASSES}}


def _confidence(p: np.ndarray, hit_rates: dict) -> dict:
    ordered = np.sort(p)[::-1]
    margin = float(ordered[0] - ordered[1])
    level = next(name for name, low, high in BANDS if low <= margin < high)
    rate, count = hit_rates.get(level, (None, 0))
    note = f"The most likely result leads the next one by {100 * margin:.0f} percentage points."
    if rate is not None:
        note += f" In {count:,} unseen test matches with a similar lead, the most likely result happened {100 * rate:.0f}% of the time."
    return {"level": level, "margin": round(margin, 4), "note": note}


def _key_features(fixture: _Fixture) -> dict[str, float]:
    history, row = fixture.state.history, fixture.frame.iloc[0]
    year = int(fixture.season[:4])
    out = {}
    for side, team_id in (("home", fixture.home_id), ("away", fixture.away_id)):
        out[f"{side}_elo"] = history._entry(team_id, fixture.competition_id, year)[0]
    for key, source in (("points_last_5", "points_5"), ("goals_scored_last_10", "goals_for_10"),
                        ("goals_conceded_last_10", "goals_against_10"), ("season_points_per_match", "season_points")):
        for side in ("home", "away"):
            out[f"{side}_{key}"] = row[f"{side}_{source}"]
    out["home_points_per_home_match"] = row["home_venue_points"]
    out["away_points_per_away_match"] = row["away_venue_points"]
    out["head_to_head_goal_difference"] = row["h2h_goal_diff"]
    return {k: round(float(v), 3) for k, v in out.items() if not np.isnan(v)}


def predict_match(home_team_id: int, away_team_id: int, competition_id: int | None = None) -> dict:
    """Outcome probabilities, expected goals and scorelines for a fixture on neutral rest.

    Raises ``ValueError`` for an impossible fixture and ``ModelNotTrained`` before the first training.
    """
    serving, fixture = _load(), _fixture(home_team_id, away_team_id, competition_id)
    bundle, frame = serving.bundle, fixture.frame
    models = []
    for key, model in bundle["models"].items():
        p = model.predict_proba(frame)[0]
        models.append({"algorithm": key, "label": model.label, "is_active": key == bundle["active"],
                       **{name: float(v) for name, v in zip(CLASSES, p, strict=True)}})
    models.sort(key=lambda m: not m["is_active"])
    deep = _sequence_model(fixture.home_id, fixture.away_id)
    if deep:
        models.append(deep)

    probabilities = {k: models[0][k] for k in CLASSES}
    p = np.array(list(probabilities.values()))
    # scorelines follow the outcome model: each result keeps its probability, the goals model
    # decides how likely the scores inside that result are
    home_rate, away_rate = bundle["goals"].rates(frame)[0]
    matrix = reconcile(score_matrix(home_rate, away_rate, bundle["goals"].rho), p)
    home_goals, away_goals = expected_goals(matrix)
    return {
        "home_team_id": fixture.home_id, "away_team_id": fixture.away_id, "competition_id": fixture.competition_id,
        "probabilities": probabilities, "expected_home_goals": round(home_goals, 3),
        "expected_away_goals": round(away_goals, 3), "likely_scorelines": top_scorelines(matrix), "models": models,
        "confidence": _confidence(p, serving.hit_rates), "key_features": _key_features(fixture),
        "features": {k: (None if np.isnan(v) else round(float(v), 5)) for k, v in frame.iloc[0].items()},
        "model_version": serving.version, "data_through": fixture.state.history.last_date,
        "warnings": fixture.warnings,
    }


def warm_up() -> None:
    """Load models, history and explainers once, so that the first visitor does not wait for them."""
    _load()
    teams = current_state().history.teams
    first, league = next((team_id, team.competition_id) for team_id, team in teams.items())
    second = next(team_id for team_id, team in teams.items() if team_id != first and team.competition_id == league)
    predict_match(first, second)
    explain_match(first, second)


# ----------------------------------------------------------------------------- explanations ---
def _explainers(serving: _Serving) -> tuple[ShapExplainer, object]:
    with _lock:
        if not serving.explainers:
            from lime.lime_tabular import LimeTabularExplainer

            bundle = serving.bundle
            model = bundle["models"][bundle["active"]]
            serving.explainers["shap"] = ShapExplainer(model.estimator, bundle["explainer_kind"], bundle["shap_background"])
            serving.explainers["lime"] = LimeTabularExplainer(
                bundle["lime_background"].to_numpy(), feature_names=FEATURE_KEYS, class_names=list(CLASSES),
                discretize_continuous=True, random_state=0)
        return serving.explainers["shap"], serving.explainers["lime"]


def _agreement(shap_values: np.ndarray, lime_values: np.ndarray, top: int = 10) -> float:
    """Spearman correlation of the signed contributions over the union of both top lists, floored at 0."""
    chosen = np.union1d(np.argsort(-np.abs(shap_values))[:top], np.argsort(-np.abs(lime_values))[:top])
    a, b = rankdata(shap_values[chosen]), rankdata(lime_values[chosen])
    if np.std(a) == 0 or np.std(b) == 0:
        return 0.0
    return round(float(max(0.0, np.corrcoef(a, b)[0, 1])), 3)


def _contributions(values: np.ndarray, frame: pd.DataFrame) -> list[dict]:
    out = []
    for i in np.argsort(-np.abs(values))[:SHOWN_FEATURES]:
        value = frame.iloc[0, i]
        out.append({"feature": FEATURE_KEYS[i], "label": FEATURE_BY_KEY[FEATURE_KEYS[i]].label,
                    "value": None if np.isnan(value) else round(float(value), 4), "contribution": round(float(values[i]), 5)})
    return out


def _fact(key: str, value: float, home: str, away: str) -> str:
    """The feature as a plain sentence, with its number."""
    side, _, rest = key.partition("_")
    team = home if side == "home" else away
    if key == "elo_diff":
        better, worse = (home, away) if value >= 0 else (away, home)
        return f"{better} are rated {abs(value):.0f} Elo points above {worse}"
    if key == "elo_trend_diff":
        better, worse = (home, away) if value >= 0 else (away, home)
        return f"Over the last 10 matches {better} gained {abs(value):.0f} more rating points than {worse}"
    if key == "h2h_goal_diff":
        better = home if value >= 0 else away
        return f"{better} have the better goal difference in recent meetings ({abs(value):.1f} per match)"
    sentences = {
        "rating_goals": "{t} are expected to score {v:.2f} goals given both sides' attack and defence ratings",
        "points_5": "{t} took {v:.1f} points per match from the last 5",
        "points_10": "{t} took {v:.1f} points per match from the last 10",
        "goals_for_5": "{t} scored {v:.1f} goals per match in the last 5",
        "goals_against_5": "{t} conceded {v:.1f} goals per match in the last 5",
        "goals_for_10": "{t} scored {v:.1f} goals per match in the last 10",
        "goals_against_10": "{t} conceded {v:.1f} goals per match in the last 10",
        "half_time_diff_10": "{t} have a half-time goal difference of {v:+.1f} per match over the last 10",
        "season_points": "{t} average {v:.2f} points per match this season",
        "matches_30d": "{t} are assumed to have a normal schedule",
        "rest_days": "{t} are assumed to have {v:.0f} days of rest",
    }
    if rest in sentences:
        return sentences[rest].format(t=team, v=value)
    if rest == "clean_sheets_10":
        return f"{team} kept a clean sheet in {100 * value:.0f}% of the last 10 matches"
    if rest == "venue_points":
        return f"{team} average {value:.2f} points per {'home' if side == 'home' else 'away'} match"
    if rest == "venue_goal_diff":
        return f"{team} have a goal difference of {value:+.1f} per {'home' if side == 'home' else 'away'} match"
    if rest == "promoted":
        return f"{team} {'are' if value else 'are not'} new to the league this season"
    share = {"league_home_win_rate": "of recent league matches ended in a home win", "league_draw_rate": "of recent league matches were drawn"}
    if key in share:
        return f"{100 * value:.0f}% {share[key]}"
    if key == "league_goals":
        return f"Recent league matches average {value:.2f} goals"
    return f"{FEATURE_BY_KEY[key].label}: {value:.2f}"


def _worth_telling(values: np.ndarray, order: list[int]) -> tuple[list[int], list[int]]:
    """Up to three factors for and two against, strongest first. Small ones get no sentence: next to the
    main reasons they would read as if they mattered as much."""
    clear = [i for i in order if abs(values[i]) >= 0.25 * np.abs(values).max()]
    return [i for i in clear if values[i] > 0][:3], [i for i in clear if values[i] < 0][:2]


def explain_match(home_team_id: int, away_team_id: int, competition_id: int | None = None) -> dict:
    """``api.PredictionExplanation`` for the most likely result of the fixture."""
    serving, fixture = _load(), _fixture(home_team_id, away_team_id, competition_id)
    bundle, frame = serving.bundle, fixture.frame
    model = bundle["models"][bundle["active"]]
    p = model.predict_proba(frame)[0]
    k = int(p.argmax())
    shap_explainer, lime_explainer = _explainers(serving)
    values, base = shap_explainer.values(frame)
    shap_values = values[0, :, k]

    filled = frame.fillna(bundle["feature_medians"])
    explanation = lime_explainer.explain_instance(
        filled.to_numpy()[0], lambda x: model.predict_proba(pd.DataFrame(x, columns=FEATURE_KEYS)),
        labels=(k,), num_features=len(FEATURE_KEYS), num_samples=LIME_SAMPLES)
    lime_values = np.zeros(len(FEATURE_KEYS))
    for i, weight in explanation.local_exp[k]:
        lime_values[i] = weight

    home, away = fixture.home, fixture.away
    result = {"home": f"a win for {home}", "draw": "a draw", "away": f"a win for {away}"}
    chosen = result[CLASSES[k]]
    percent = whole_percentages(p)
    others = " and ".join(f"{percent[i]}% for {result[CLASSES[i]]}" for i in range(3) if i != k)
    narrative = [f"The model gives {percent[k]}% to {chosen}, {others}."]
    # sentences are about the two teams; league-wide and schedule inputs stay in the contribution lists
    order = [i for i in np.argsort(-np.abs(shap_values)) if not np.isnan(frame.iloc[0, i])
             and FEATURE_BY_KEY[FEATURE_KEYS[i]].group not in {"League", "Schedule"} and FEATURE_KEYS[i] != "season_matches"]
    support, against = _worth_telling(shap_values, order)
    narrative += [f"{_fact(FEATURE_KEYS[i], frame.iloc[0, i], home, away)}. This raises the chance of {chosen}." for i in support]
    narrative += [f"{_fact(FEATURE_KEYS[i], frame.iloc[0, i], home, away)}. This lowers it." for i in against]
    agreement = _agreement(shap_values, lime_values)
    narrative.append(f"SHAP and LIME, two independent methods, {'largely agree' if agreement >= 0.6 else 'agree in part' if agreement >= 0.3 else 'disagree'} "
                     f"on what matters here (rank agreement {agreement:.2f}).")

    limitations = [
        "Injuries, suspensions, line-ups, transfers and cup or European matches are not in the data.",
        f"The fixture has no date, so both sides are given {NEUTRAL_REST_DAYS} days of rest and a normal schedule.",
        "Contributions describe the model, not causes. Ratings, points and goals overlap, so credit is shared between "
        "them and a single value can point an unexpected way.",
        "LIME is a local approximation from random samples and explains probabilities, while SHAP explains the "
        f"{'probability' if shap_explainer.output_space == 'probability' else 'raw score'}.",
    ]
    if model.calibrator is not None:
        limitations.append(f"SHAP explains the score before the final calibration step ({model.calibrator.name}).")
    missing = [FEATURE_BY_KEY[f].label for f in FEATURE_KEYS if np.isnan(frame.iloc[0][f])]
    if missing:
        limitations.append(f"Missing inputs, treated as unknown or typical: {', '.join(missing[:4])}"
                           f"{' and others' if len(missing) > 4 else ''}.")
    limitations += fixture.warnings
    space = "probability" if shap_explainer.output_space == "probability" else "log-odds score of the explained result, before calibration"
    return {
        "explained_class": CLASSES[k], "output_space": space, "base_value": round(float(base[k]), 5),
        "shap": _contributions(shap_values, frame), "lime": _contributions(lime_values, frame), "agreement": agreement,
        "narrative": narrative, "limitations": limitations, "model_version": serving.version,
        "method": f"{shap_explainer.method} on {CANDIDATE_BY_KEY[bundle['active']].label}",
    }


def refresh_state() -> None:
    """Drop the cached team state, so the next prediction reads newly ingested results."""
    refresh()
