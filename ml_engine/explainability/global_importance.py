"""Global explanations, computed at training time and served from the registry report."""

from __future__ import annotations

from shared.registry import ModelNotTrained, active_version

LABELS = {"match_outcome": "Match outcome model", "xg": "Expected goals (xG) model"}


def explainable_models() -> list[str]:
    """Names of active models that have a stored explanation."""
    names = []
    for name in LABELS:
        try:
            if active_version(name).report.get("global_explanation"):
                names.append(name)
        except ModelNotTrained:
            continue
    return names


def global_explanation(name: str) -> dict:
    """``api.GlobalExplanation`` for the active version of ``name``."""
    if name not in LABELS:
        raise KeyError(f"No global explanation is available for '{name}'")
    row = active_version(name)
    stored = row.report["global_explanation"]
    return {"model": name, "label": LABELS[name], "algorithm": row.algorithm, "version": row.version,
            "method": stored["method"], "importances": stored["importances"], "dependence": stored["dependence"],
            "limitations": stored["limitations"]}
