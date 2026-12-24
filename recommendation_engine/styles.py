"""Playing styles: style features, K-Means per position group, labels from cluster centres, 2D map."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import adjusted_rand_score, silhouette_score

from ml_engine.metrics_catalogue import METRIC_BY_KEY
from recommendation_engine.config import (
    CLUSTER_RANGE,
    EXTRA_STYLE_LABELS,
    GROUP_NAMES,
    GROUP_OFFSETS,
    MAP_FEATURES,
    MIN_MINUTES,
    SIMILARITY_EXTRA,
    STYLE_FEATURES,
    STYLES,
)

GROUPS = ("GK", "DF", "MF", "FW")
SEEDS = range(8)
MIN_STABILITY, MIN_SILHOUETTE_SHARE = 0.65, 0.55


def style_label(key: str) -> str:
    return METRIC_BY_KEY[key].label if key in METRIC_BY_KEY else EXTRA_STYLE_LABELS[key]


def _grid(value) -> np.ndarray:
    if value is None or isinstance(value, float):
        return np.full((12, 8), np.nan)
    return np.asarray(json.loads(value) if isinstance(value, str) else value, dtype=float)


def add_style_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Add the positional features of the 12 x 8 touch grid to a ``metric_frame`` result."""
    grids = np.stack([_grid(v) for v in frame["touch_grid"]]) if len(frame) else np.empty((0, 12, 8))
    total = grids.sum(axis=(1, 2))
    total = np.where(total > 0, total, np.nan)
    height = (np.arange(12) + 0.5) / 12 * 100
    return frame.assign(
        touch_height=(grids.sum(axis=2) * height).sum(axis=1) / total,
        # the two 10-yard strips along each touchline
        wide_share=100 * grids[:, :, [0, 1, 6, 7]].sum(axis=(1, 2)) / total,
        outside_box_share=100 * (1 - grids[:, :2, :].sum(axis=(1, 2)) / total),
        long_pass_share=100 * frame["long_balls"] / frame["passes"].where(frame["passes"] > 0),
    )


class StyleScaler:
    """Winsorise at the 2.5th and 97.5th percentile, then standardise. Nulls become the average."""

    def __init__(self, features: list[str]) -> None:
        self.features = features

    def fit(self, frame: pd.DataFrame) -> StyleScaler:
        values = frame[self.features].astype(float)
        self.low, self.high = values.quantile(0.025), values.quantile(0.975)
        clipped = values.clip(self.low, self.high, axis=1)
        self.mean, self.std = clipped.mean(), clipped.std(ddof=0).replace(0, 1.0)
        return self

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        values = frame[self.features].astype(float).clip(self.low, self.high, axis=1)
        return ((values - self.mean) / self.std).fillna(0.0)


def choose_k(z: np.ndarray, k_range: tuple[int, int]) -> tuple[int, list[dict]]:
    """The most detailed clustering that is still reproducible.

    For each k the data is clustered from 8 seeds on random 80% samples; stability is the mean
    agreement (adjusted Rand index) of those clusterings with the full one. A k qualifies when
    stability is at least 0.65, its silhouette is at least 55% of the best one, and no cluster holds
    under 5% of players. The largest qualifying k is used. The silhouette on its own always prefers
    the smallest k here, which only rediscovers positions (centre back against full back).
    """
    trials = []
    for k in range(k_range[0], k_range[1] + 1):
        full = KMeans(k, n_init=20, random_state=0).fit(z)
        agreement = []
        for seed in SEEDS:
            rows = np.random.default_rng(seed).choice(len(z), int(0.8 * len(z)), replace=False)
            sample = KMeans(k, n_init=5, random_state=seed).fit(z[rows])
            agreement.append(adjusted_rand_score(full.labels_, sample.predict(z)))
        trials.append({"k": k, "silhouette": float(silhouette_score(z, full.labels_)), "inertia": float(full.inertia_),
                       "stability": float(np.mean(agreement)),
                       "smallest_share": float(np.bincount(full.labels_).min() / len(z))})
    best = max(t["silhouette"] for t in trials)
    usable = [t for t in trials if t["stability"] >= MIN_STABILITY and t["smallest_share"] >= 0.05
              and t["silhouette"] >= MIN_SILHOUETTE_SHARE * best]
    if not usable:
        return max(trials, key=lambda t: t["silhouette"])["k"], trials
    return max(t["k"] for t in usable), trials


def label_clusters(centres: pd.DataFrame, group: str) -> list[tuple[str, str]]:
    """Match each centre (rows, in standard deviations) to the football style that fits it best."""
    styles = STYLES[group]
    fit = np.array([[sum(w * centre[f] for f, w in rule.items()) / np.sqrt(sum(w * w for w in rule.values()))
                     for _, _, rule in styles] for _, centre in centres.iterrows()])
    clusters, chosen = linear_sum_assignment(-fit)
    names = dict(zip(clusters, chosen, strict=True))
    return [styles[names[i]][:2] for i in range(len(centres))]


def defining_traits(centre: pd.Series, count: int = 5) -> list[dict]:
    order = centre.abs().sort_values(ascending=False).index[:count]
    return [{"metric": f, "label": style_label(f), "z": round(float(centre[f]), 2)} for f in order]


def fit_styles(frame: pd.DataFrame) -> tuple[dict, dict]:
    """Cluster every position group. ``frame`` is ``add_style_features(metric_frame(...))``."""
    players = frame[frame["minutes"] >= MIN_MINUTES]
    bundle: dict = {"groups": {}}
    report: dict = {"groups": {}}
    for group in GROUPS:
        members = players[players["position_group"] == group]
        scaler = StyleScaler(STYLE_FEATURES[group]).fit(members)
        z = scaler.transform(members)
        k, trials = choose_k(z.to_numpy(), CLUSTER_RANGE[group])
        model = KMeans(k, n_init=50, random_state=0).fit(z.to_numpy())
        centres = pd.DataFrame(model.cluster_centers_, columns=z.columns)
        labels = label_clusters(centres, group)
        clusters = [{
            "id": GROUP_OFFSETS[group] + i, "label": labels[i][0], "position_group": group, "size": int((model.labels_ == i).sum()),
            "description": f"{labels[i][1]} Compared with other {GROUP_NAMES[group]}.",
            "defining_traits": defining_traits(centres.loc[i]),
        } for i in range(k)]
        bundle["groups"][group] = {"scaler": scaler, "kmeans": model, "clusters": clusters,
                                   "similarity_scaler": StyleScaler(STYLE_FEATURES[group] + SIMILARITY_EXTRA[group]).fit(members)}
        report["groups"][group] = {"players": len(members), "k": k, "trials": trials,
                                   "silhouette": next(t["silhouette"] for t in trials if t["k"] == k),
                                   "stability": next(t["stability"] for t in trials if t["k"] == k), "clusters": clusters,
                                   "features": STYLE_FEATURES[group]}
    sizes = {g: r["players"] for g, r in report["groups"].items()}
    report["silhouette"] = sum(report["groups"][g]["silhouette"] * n for g, n in sizes.items()) / sum(sizes.values())

    # one shared map: axes are fitted on outfield players, goalkeepers are placed on the same axes
    outfield = players[players["position_group"] != "GK"]
    map_scaler = StyleScaler(MAP_FEATURES).fit(outfield)
    pca = PCA(2, random_state=0).fit(map_scaler.transform(outfield).to_numpy())
    signs = np.array([np.sign(axis[np.abs(axis).argmax()]) for axis in pca.components_])
    bundle["map"] = {"scaler": map_scaler, "pca": pca, "signs": signs}
    report["map"] = {"explained_variance": [float(v) for v in pca.explained_variance_ratio_], "axes": [
        [{"metric": f, "label": style_label(f), "loading": round(float(w * s), 3)}
         for f, w in sorted(zip(MAP_FEATURES, axis, strict=True), key=lambda t: -abs(t[1]))[:5]]
        for axis, s in zip(pca.components_, signs, strict=True)]}
    return bundle, report


def assign(bundle: dict, frame: pd.DataFrame) -> pd.DataFrame:
    """Cluster id, cluster label and map position for every row of ``frame``."""
    out = pd.DataFrame(index=frame.index, columns=["cluster_id", "cluster_label"], dtype=object)
    for group, parts in bundle["groups"].items():
        rows = frame.index[frame["position_group"] == group]
        if len(rows):
            ids = parts["kmeans"].predict(parts["scaler"].transform(frame.loc[rows]).to_numpy())
            out.loc[rows, "cluster_id"] = ids + GROUP_OFFSETS[group]
            out.loc[rows, "cluster_label"] = [parts["clusters"][i]["label"] for i in ids]
    xy = bundle["map"]["pca"].transform(bundle["map"]["scaler"].transform(frame).to_numpy()) * bundle["map"]["signs"]
    return out.assign(pca_x=xy[:, 0], pca_y=xy[:, 1])
