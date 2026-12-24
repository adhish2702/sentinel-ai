"""Shared SHAP plumbing: raw values per class, and global summaries stored in the registry report."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

_METHODS = {"linear": "SHAP LinearExplainer", "tree": "SHAP TreeExplainer", "agnostic": "SHAP PermutationExplainer"}


class ShapExplainer:
    """SHAP values of a fitted pipeline on its raw score, per input feature.

    Preprocessing inside the pipelines is one-to-one (imputation and scaling), so each transformed
    column still is one input feature and no attribution has to be split. ``agnostic`` is the
    fallback for models without a dedicated explainer; it explains probabilities instead of scores.
    """

    def __init__(self, pipeline: Pipeline, kind: str, background: pd.DataFrame) -> None:
        import shap  # slow to import, and plain predictions do not need it

        self.kind, self.method = kind, _METHODS[kind]
        self.steps, self.model = pipeline[:-1], pipeline[-1]
        # a random forest averages probabilities, so its trees are explained on that scale
        probability = kind == "agnostic" or type(self.model).__name__ == "RandomForestClassifier"
        self.output_space = "probability" if probability else "log-odds"
        prepared = self._prepare(background)
        if kind == "linear":
            self.explainer = shap.LinearExplainer(self.model, shap.maskers.Independent(prepared, max_samples=len(prepared)))
        elif kind == "tree":
            self.explainer = shap.TreeExplainer(self.model)
        else:
            self.explainer = shap.PermutationExplainer(self.model.predict_proba, prepared[:50], seed=0)

    def _prepare(self, frame: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.steps.transform(frame)) if len(self.steps) else frame.to_numpy(dtype=float)

    def values(self, frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """``(values[rows, features, outputs], base[outputs])``. Binary models have one output."""
        x = self._prepare(frame)
        if self.kind == "agnostic":
            result = self.explainer(x, silent=True)
            return np.asarray(result.values, dtype=float), np.asarray(result.base_values, dtype=float)[0]
        with warnings.catch_warnings():
            # shap announces a past change of LightGBM's return type on every call
            warnings.filterwarnings("ignore", message="LightGBM binary classifier")
            values = self.explainer.shap_values(x)
        if isinstance(values, list):
            values = np.stack(values, axis=-1)
        values = np.asarray(values, dtype=float)
        if values.ndim == 2:
            values = values[:, :, None]
        base = np.atleast_1d(np.asarray(self.explainer.expected_value, dtype=float))
        return values, base


def global_summary(values: np.ndarray, frame: pd.DataFrame, info: dict[str, tuple[str, str]], *,
                   output: int, top_dependence: int = 6, points: int = 200, seed: int = 0) -> dict:
    """Importance (mean absolute SHAP over all outputs) and dependence points for ``output``.

    ``direction`` says whether higher values of the feature push the chosen output up or down.
    """
    importance = np.abs(values).mean(axis=(0, 2))
    importances = []
    for i, key in enumerate(frame.columns):
        column, effect = frame[key].to_numpy(float), values[:, i, output]
        seen = ~np.isnan(column)
        varies = seen.sum() > 10 and np.std(column[seen]) > 0 and np.std(effect[seen]) > 0
        slope = float(np.corrcoef(column[seen], effect[seen])[0, 1]) if varies else 0.0
        direction = "increases" if slope > 0.1 else "decreases" if slope < -0.1 else "mixed"
        importances.append({"feature": key, "label": info[key][0], "group": info[key][1],
                            "importance": round(float(importance[i]), 5), "direction": direction})
    importances.sort(key=lambda row: -row["importance"])
    rows = np.random.default_rng(seed).permutation(len(frame))[:points]
    dependence = []
    for row in importances[:top_dependence]:
        i = frame.columns.get_loc(row["feature"])
        column = frame.iloc[rows, i].to_numpy(float)
        dependence.append({"feature": row["feature"], "label": row["label"], "points": [
            {"value": round(float(v), 4), "shap": round(float(s), 4)}
            for v, s in sorted(zip(column, values[rows, i, output], strict=True)) if not np.isnan(v)]})
    return {"importances": importances, "dependence": dependence}
