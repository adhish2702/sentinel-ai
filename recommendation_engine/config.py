"""Every hand-set choice behind player scores, styles and labels, in one place.

Change a weight here, retrain with ``python -m mlops.train --pipeline players``, and the scores,
their explanations and the documentation table in the registry report follow.
"""

from __future__ import annotations

MIN_MINUTES = 900  # ten full matches: below this, per-90 rates are too noisy to score
GROUP_NAMES = {"GK": "goalkeepers", "DF": "defenders", "MF": "midfielders", "FW": "forwards"}
GROUP_OFFSETS = {"GK": 0, "DF": 10, "MF": 20, "FW": 30}  # keeps cluster ids unique across groups

# ---- performance score: component -> (label, {metric: weight inside the component})
COMPONENTS: dict[str, tuple[str, dict[str, float]]] = {
    "goal_threat": ("Goal threat", {"npxg_p90": 0.45, "np_goals_p90": 0.35, "touches_in_box_p90": 0.20}),
    "creation": ("Chance creation", {"xa_p90": 0.45, "key_passes_p90": 0.25, "assists_p90": 0.15,
                                     "passes_into_box_p90": 0.15}),
    "progression": ("Ball progression", {"progressive_passes_p90": 0.35, "progressive_carries_p90": 0.30,
                                         "passes_final_third_p90": 0.20, "dribbles_completed_p90": 0.15}),
    "possession": ("Ball retention", {"pass_accuracy_pct": 0.50, "turnovers_p90": 0.30, "long_ball_accuracy_pct": 0.20}),
    "defending": ("Defensive work", {"interceptions_p90": 0.30, "tackles_won_p90": 0.25, "ball_recoveries_p90": 0.20,
                                     "blocks_p90": 0.15, "tackle_success_pct": 0.10}),
    "pressing": ("Pressing", {"pressures_p90": 0.60, "counterpressures_p90": 0.40}),
    "aerial": ("Aerial play", {"aerial_win_pct": 0.50, "aerials_won_p90": 0.50}),
    "shot_stopping": ("Shot stopping", {"goals_prevented_p90": 0.60, "save_pct": 0.40}),
    "goals_against": ("Goals against", {"goals_conceded_p90": 1.0}),
    "distribution": ("Distribution", {"pass_accuracy_pct": 0.40, "long_ball_accuracy_pct": 0.40,
                                      "progressive_passes_p90": 0.20}),
}
# Percentiles are always within the position group. Weights follow the role inside the group, because a
# centre back and a wing back are not asked to do the same job.
ROLE_WEIGHTS: dict[str, dict[str, float]] = {
    "goalkeeper": {"shot_stopping": 0.65, "distribution": 0.25, "goals_against": 0.10},
    "centre back": {"defending": 0.35, "aerial": 0.25, "possession": 0.20, "progression": 0.15, "goal_threat": 0.05},
    "full back": {"defending": 0.30, "progression": 0.25, "creation": 0.20, "possession": 0.15, "pressing": 0.05,
                  "aerial": 0.05},
    "defensive midfielder": {"defending": 0.35, "progression": 0.25, "possession": 0.20, "pressing": 0.10,
                             "creation": 0.05, "aerial": 0.05},
    "central midfielder": {"progression": 0.25, "defending": 0.20, "creation": 0.20, "possession": 0.15,
                           "pressing": 0.10, "goal_threat": 0.10},
    "attacking midfielder": {"creation": 0.35, "goal_threat": 0.25, "progression": 0.20, "possession": 0.10,
                             "pressing": 0.10},
    "winger": {"goal_threat": 0.30, "creation": 0.30, "progression": 0.25, "pressing": 0.10, "possession": 0.05},
    "striker": {"goal_threat": 0.50, "creation": 0.20, "aerial": 0.10, "pressing": 0.10, "progression": 0.05,
                "possession": 0.05},
}


def role_of(position: str) -> str:
    """Scoring role for a StatsBomb position name."""
    if position == "Goalkeeper":
        return "goalkeeper"
    if "Center Back" in position:
        return "centre back"
    if "Back" in position:
        return "full back"
    if "Defensive Midfield" in position:
        return "defensive midfielder"
    if "Center Midfield" in position:
        return "central midfielder"
    if "Midfield" in position:
        return "attacking midfielder"
    return "winger" if "Wing" in position else "striker"


# ---- hidden value: geometric mean of underlying output and low exposure (both 0-100)
# goals and assists are left out of "underlying", so finishing luck cannot create a hidden gem
HEADLINE_METRICS = {"np_goals_p90", "assists_p90", "goals_conceded_p90"}
EXPOSURE_WEIGHTS = {"team_strength": 0.40, "minutes": 0.25, "headline": 0.20, "overperformance": 0.15}

# ---- playing style: inputs of clustering, similarity and the map
EXTRA_STYLE_LABELS = {
    "touch_height": "Average touch position up the pitch",
    "wide_share": "Share of touches near the touchlines",
    "outside_box_share": "Touches outside the own penalty area",
    "long_pass_share": "Share of passes that are long",
}
STYLE_FEATURES: dict[str, list[str]] = {
    "GK": ["outside_box_share", "long_pass_share", "passes_p90", "pass_accuracy_pct", "progressive_passes_p90",
           "ball_recoveries_p90", "saves_p90"],
    "DF": ["touch_height", "wide_share", "crosses_p90", "progressive_carries_p90", "dribbles_completed_p90",
           "passes_p90", "progressive_passes_p90", "long_balls_p90", "clearances_p90", "aerials_won_p90",
           "tackles_won_p90", "interceptions_p90", "pressures_p90"],
    "MF": ["touch_height", "wide_share", "shots_p90", "touches_in_box_p90", "key_passes_p90", "crosses_p90",
           "passes_p90", "progressive_passes_p90", "long_balls_p90", "progressive_carries_p90",
           "dribbles_completed_p90", "tackles_won_p90", "interceptions_p90", "pressures_p90", "aerials_won_p90"],
    "FW": ["touch_height", "wide_share", "shots_p90", "touches_in_box_p90", "key_passes_p90", "crosses_p90",
           "passes_p90", "progressive_passes_p90", "progressive_carries_p90", "dribbles_completed_p90",
           "aerials_won_p90", "pressures_p90", "tackles_won_p90"],
}
# added to the style vector when comparing two players, so similarity also reflects level of output
SIMILARITY_EXTRA: dict[str, list[str]] = {
    "GK": ["goals_prevented_p90", "long_ball_accuracy_pct"],
    "DF": ["pass_accuracy_pct", "xa_p90", "npxg_p90"],
    "MF": ["pass_accuracy_pct", "xa_p90", "npxg_p90", "turnovers_p90"],
    "FW": ["pass_accuracy_pct", "xa_p90", "npxg_p90", "np_goals_p90", "turnovers_p90"],
}
MAP_FEATURES = ["touch_height", "wide_share", "shots_p90", "touches_in_box_p90", "key_passes_p90", "crosses_p90",
                "passes_p90", "progressive_passes_p90", "long_balls_p90", "progressive_carries_p90",
                "dribbles_completed_p90", "clearances_p90", "aerials_won_p90", "tackles_won_p90",
                "interceptions_p90", "pressures_p90"]

# ---- cluster labels: each style is a weighted reading of the cluster centre (in standard deviations).
# Clusters are matched to the styles that fit them best, one style per cluster.
CLUSTER_RANGE = {"GK": (2, 4), "DF": (3, 6), "MF": (3, 7), "FW": (3, 6)}
STYLES: dict[str, list[tuple[str, str, dict[str, float]]]] = {
    "GK": [
        ("Build-up goalkeeper", "Plays short, sees a lot of the ball and starts attacks.",
         {"pass_accuracy_pct": 1, "passes_p90": 0.7, "long_pass_share": -1}),
        ("Long-ball goalkeeper", "Sends most passes long and rarely builds up from the back.",
         {"long_pass_share": 1, "pass_accuracy_pct": -1}),
        ("Busy shot-stopper", "Faces many shots behind a defence under pressure.",
         {"saves_p90": 1.5, "passes_p90": -0.3}),
        ("Proactive goalkeeper", "Involved often: more recoveries and passes, also from outside the penalty area.",
         {"outside_box_share": 1, "ball_recoveries_p90": 1, "passes_p90": 0.7}),
    ],
    "DF": [
        ("Attacking full-back", "Plays high and wide, carries the ball forward and crosses often.",
         {"wide_share": 0.8, "crosses_p90": 1.2, "progressive_carries_p90": 1, "touch_height": 1}),
        ("Defensive full-back", "Holds the flank first: tackles and interceptions, fewer crosses.",
         {"wide_share": 1, "tackles_won_p90": 0.8, "crosses_p90": -0.4, "progressive_carries_p90": -0.5,
          "aerials_won_p90": -0.2}),
        ("Ball-playing centre-back", "Central defender who starts attacks with many and progressive passes.",
         {"wide_share": -1, "passes_p90": 1, "progressive_passes_p90": 1, "long_balls_p90": 0.5}),
        ("Penalty-box defender", "Central defender who clears, blocks and heads the ball away.",
         {"wide_share": -0.8, "clearances_p90": 1.2, "aerials_won_p90": 0.8, "passes_p90": -0.7}),
        ("Front-foot stopper", "Steps out to press, tackle and intercept high up.",
         {"wide_share": -0.6, "pressures_p90": 1, "interceptions_p90": 0.8, "tackles_won_p90": 0.8}),
        ("Possession full-back", "Wide defender who joins the passing game rather than crossing early.",
         {"wide_share": 0.8, "passes_p90": 1, "progressive_passes_p90": 1, "touch_height": 0.5}),
    ],
    "MF": [
        ("Deep-lying playmaker", "Sees the ball most, passes long and forward from deep positions.",
         {"passes_p90": 1.2, "progressive_passes_p90": 1, "long_balls_p90": 1, "touch_height": -0.5, "shots_p90": -0.2}),
        ("Ball-winning midfielder", "Wins the ball back: tackles, interceptions and duels in central areas.",
         {"tackles_won_p90": 1, "interceptions_p90": 1, "touch_height": -0.6, "key_passes_p90": -0.7,
          "passes_p90": -0.3}),
        ("Advanced playmaker", "Creates chances between the lines with key passes and dribbles.",
         {"key_passes_p90": 1.2, "progressive_carries_p90": 0.6, "progressive_passes_p90": 0.7, "touch_height": 0.6,
          "passes_p90": 0.4}),
        ("Wide attacking midfielder", "Attacks from the flank or half-space with carries, dribbles and crosses.",
         {"wide_share": 1, "crosses_p90": 1, "progressive_carries_p90": 0.8, "dribbles_completed_p90": 0.8, "passes_p90": -0.4}),
        ("Goal-scoring midfielder", "Arrives in the box and shoots often.",
         {"shots_p90": 1, "touches_in_box_p90": 1.2, "aerials_won_p90": 0.3, "wide_share": -0.3, "crosses_p90": -0.3}),
        ("Box-to-box midfielder", "Covers ground in both directions with pressing and a bit of everything.",
         {"pressures_p90": 1, "aerials_won_p90": 0.5, "shots_p90": 0.2, "passes_p90": -0.3, "wide_share": -0.4,
          "long_balls_p90": -0.3}),
        ("Holding midfielder", "Keeps position in front of the defence and circulates the ball.",
         {"touch_height": -1, "progressive_carries_p90": -0.7, "shots_p90": -0.7, "key_passes_p90": -0.6,
          "wide_share": -0.5}),
    ],
    "FW": [
        ("Penalty-box striker", "Lives near goal: many shots and box touches, little build-up.",
         {"touches_in_box_p90": 1.1, "shots_p90": 1.1, "wide_share": -0.7, "progressive_passes_p90": -0.5,
          "crosses_p90": -0.4}),
        ("Target forward", "Wins headers and holds the ball up for others.",
         {"aerials_won_p90": 1.5, "dribbles_completed_p90": -0.7, "wide_share": -0.5, "progressive_carries_p90": -0.5}),
        ("Creative attacker", "Attacks and creates: dribbles, carries and key passes at high volume.",
         {"key_passes_p90": 1, "dribbles_completed_p90": 0.9, "progressive_passes_p90": 0.8, "shots_p90": 0.6,
          "passes_p90": 0.6}),
        ("Touchline winger", "Hugs the flank, carries the ball and crosses.",
         {"wide_share": 1.2, "crosses_p90": 1.2, "shots_p90": -0.6, "touches_in_box_p90": -0.5}),
        ("Two-way winger", "Starts deeper, tackles and presses, and touches the ball less in the box.",
         {"touch_height": -1, "pressures_p90": 0.8, "tackles_won_p90": 1, "touches_in_box_p90": -0.6, "wide_share": 0.4}),
        ("Supporting striker", "Central forward with moderate volumes in every phase, sharing the attack with others.",
         {"wide_share": -0.8, "key_passes_p90": -0.6, "progressive_carries_p90": -0.6, "passes_p90": -0.5, "crosses_p90": -0.6,
          "aerials_won_p90": -0.3}),
    ],
}
