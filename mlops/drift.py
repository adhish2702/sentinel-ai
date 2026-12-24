"""Data drift between the period the models learned from and the matches played now.

Usage: python -m mlops.drift [--metrics-file PATH]

Two groups of features are compared: what happened in matches (goals and outcomes) and, when the
feature builder is available, the inputs the match model receives. Evidently 0.7.23, the current
release, cannot be imported next to pandas 3 (it needs ``infer_dtype_from_object``, which pandas
removed), so the statistics are computed with scipy. The two distances and the 0.1 threshold are
the ones Evidently uses by default for samples of this size:

* numbers: Wasserstein distance divided by the reference standard deviation
* shares and features with few values: Jensen-Shannon distance

Both grow with the size of the shift and not with the number of matches, unlike a p-value.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import yaml
from scipy.spatial.distance import jensenshannon
from scipy.stats import wasserstein_distance

from shared.config import REPO_ROOT, get_settings

log = logging.getLogger("sentinel.drift")

WASSERSTEIN, JENSEN_SHANNON = "Wasserstein distance (normalised)", "Jensen-Shannon distance"
MAX_CATEGORIES = 5  # a feature with this many distinct values or fewer is compared as categories
MIN_MATCHES = 100
RESULTS, INPUTS = "Match results", "Model inputs"


@dataclass(frozen=True)
class DriftParams:
    reference_from: str
    reference_to: str
    current_from: str
    feature_threshold: float
    dataset_share: float


def load_params(path: Path = REPO_ROOT / "params.yaml") -> DriftParams:
    return DriftParams(**yaml.safe_load(path.read_text(encoding="utf-8"))["drift"])


def match_features(matches: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """Per-match values that every league publishes, and their labels."""
    home, away = matches["home_goals"].astype(float), matches["away_goals"].astype(float)
    half = matches["home_goals_ht"].astype(float) + matches["away_goals_ht"].astype(float)
    total = home + away
    columns = {
        "home_goals": ("Home goals", home),
        "away_goals": ("Away goals", away),
        "total_goals": ("Total goals", total),
        "half_time_goals": ("First-half goals", half),
        "second_half_goals": ("Second-half goals", total - half),
        "goal_difference": ("Goal difference (home minus away)", home - away),
        "home_win": ("Home win rate", (home > away).astype(float)),
        "draw": ("Draw rate", (home == away).astype(float)),
        "both_scored": ("Both teams scored", ((home > 0) & (away > 0)).astype(float)),
        "over_2_5": ("Three or more goals", (total > 2).astype(float)),
        "goalless": ("Goalless draw", (total == 0).astype(float)),
    }
    return (pd.DataFrame({key: values for key, (_, values) in columns.items()}, index=matches.index),
            {key: label for key, (label, _) in columns.items()})


def model_inputs(matches: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """Pre-match inputs of the match model for the same rows, from the shared feature builder."""
    from ml_engine.feature_engineering.match_features import FEATURE_BY_KEY, build_features

    frame = build_features(matches)
    frame.index = matches.set_index("id").index.get_indexer(frame.index)
    frame = frame.sort_index().set_axis(matches.index)
    return frame, {key: FEATURE_BY_KEY[key].label for key in frame.columns}


def _score(reference: np.ndarray, current: np.ndarray) -> tuple[str, float]:
    values = np.unique(np.concatenate([reference, current]))
    if len(values) <= MAX_CATEGORIES:
        shares = [np.array([(sample == v).mean() for v in values]) for sample in (reference, current)]
        return JENSEN_SHANNON, float(jensenshannon(*shares))
    return WASSERSTEIN, float(wasserstein_distance(reference, current) / max(reference.std(), 1e-3))


def compare(reference: pd.DataFrame, current: pd.DataFrame, labels: dict[str, str], group: str,
            threshold: float) -> list[dict]:
    rows = []
    for key in reference.columns:
        a, b = reference[key].dropna().to_numpy(float), current[key].dropna().to_numpy(float)
        row = {"feature": key, "label": labels[key], "group": group, "threshold": threshold,
               "reference_missing": round(1 - len(a) / len(reference), 4),
               "current_missing": round(1 - len(b) / len(current), 4)}
        if min(len(a), len(b)) < MIN_MATCHES:
            # not measurable is not the same as stable, so the row says so
            row |= {"method": "not measured: too few values", "score": None, "drifted": False,
                    "reference_mean": None, "current_mean": None}
        else:
            method, score = _score(a, b)
            row |= {"method": method, "score": round(score, 4), "drifted": score >= threshold,
                    "reference_mean": round(float(a.mean()), 4), "current_mean": round(float(b.mean()), 4)}
        rows.append(row)
    return rows


def _period(frame: pd.DataFrame, end: str | None = None) -> str:
    seasons = sorted(frame["season"].unique())
    last = end or seasons[-1]
    return f"{seasons[0]} to {last} ({len(frame):,} matches)"


def compute_report(matches: pd.DataFrame, params: DriftParams, *, with_inputs: bool = True) -> dict:
    """``api.DriftReport`` as a JSON-serialisable dict. ``matches`` must hold the full history."""
    matches = matches.reset_index(drop=True)
    season = matches["season"]
    in_reference = season.between(params.reference_from, params.reference_to)
    in_current = season >= params.current_from
    for label, mask in (("reference", in_reference), ("current", in_current)):
        if mask.sum() < MIN_MATCHES:
            raise ValueError(f"The {label} period has {mask.sum()} matches, at least {MIN_MATCHES} are needed. "
                             "Check the seasons in params.yaml and the ingested data.")
    values, labels = match_features(matches)
    features = compare(values[in_reference], values[in_current], labels, RESULTS, params.feature_threshold)
    if with_inputs:
        values, labels = model_inputs(matches)
        features += compare(values[in_reference], values[in_current], labels, INPUTS, params.feature_threshold)
    measured = [row for row in features if row["score"] is not None]
    share = sum(row["drifted"] for row in measured) / len(measured)
    return {
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "reference_period": _period(matches[in_reference]),
        "current_period": _period(matches[in_current], str(pd.to_datetime(matches[in_current]["date"]).max().date())),
        "dataset_drift": share >= params.dataset_share,
        "drifted_share": round(share, 4),
        "features": sorted(features, key=lambda r: (r["group"] != RESULTS, -(r["score"] or 0))),
        "engine": f"scipy {scipy.__version__}",
    }


# ------------------------------------------------------------------------------- persistence ---
def report_dir() -> Path:
    return get_settings().runtime_dir / "reports" / "drift"


def _write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def render_html(report: dict) -> str:
    def cell(value) -> str:
        return "" if value is None else html.escape(f"{value:,.3f}" if isinstance(value, float) else str(value))

    rows = "".join(
        f"<tr class='{'drifted' if r['drifted'] else ''}'><td>{cell(r['group'])}</td><td>{cell(r['label'])}</td>"
        f"<td>{cell(r['method'])}</td><td class=n>{cell(r['score'])}</td><td class=n>{cell(r['threshold'])}</td>"
        f"<td class=n>{cell(r['reference_mean'])}</td><td class=n>{cell(r['current_mean'])}</td>"
        f"<td>{'Drifted' if r['drifted'] else 'Stable' if r['score'] is not None else 'Not measured'}</td></tr>"
        for r in report["features"])
    verdict = "Dataset drift detected" if report["dataset_drift"] else "No dataset drift"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Drift report</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:1100px;padding:0 1rem;color:#1b1f24}}
table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:.4rem .6rem;border-bottom:1px solid #d9dde2}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}.drifted td:last-child{{font-weight:600;color:#a3340b}}</style>
<h1>{verdict}</h1>
<p>{report['drifted_share']:.0%} of the measured features drifted. Generated {cell(report['generated_at'])} with {cell(report['engine'])}.</p>
<p>Reference: {cell(report['reference_period'])}<br>Current: {cell(report['current_period'])}</p>
<table><thead><tr><th>Group<th>Feature<th>Method<th class=n>Score<th class=n>Threshold<th class=n>Reference mean
<th class=n>Current mean<th>Result</tr></thead><tbody>{rows}</tbody></table></html>
"""


def run_drift_report(on_progress: Callable[[float, str], None] | None = None) -> dict:
    """Compute, save (JSON and HTML in the runtime directory) and return the report."""
    progress = on_progress or (lambda fraction, message: None)
    path = get_settings().processed_dir / "matches.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist. Run: python -m ml_engine.data.ingest")
    progress(0.1, "Loading matches")
    matches = pd.read_parquet(path)
    progress(0.3, "Comparing the reference and current periods")
    report = compute_report(matches, load_params())
    progress(0.9, "Saving the report")
    folder = report_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.fromisoformat(report["generated_at"]).strftime("%Y%m%d-%H%M%S")
    payload = json.dumps(report, indent=2, allow_nan=False)
    _write(folder / f"{stamp}.json", payload)
    _write(folder / f"{stamp}.html", render_html(report))
    _write(folder / "latest.json", payload)
    progress(1.0, f"{sum(r['drifted'] for r in report['features'])} of {len(report['features'])} features drifted")
    return report


def latest_drift_report() -> dict | None:
    path = report_dir() / "latest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_metrics(report: dict, path: Path) -> None:
    payload = {"reference_period": report["reference_period"], "current_period": report["current_period"],
               "drifted_share": report["drifted_share"], "engine": report["engine"],
               "scores": {r["feature"]: r["score"] for r in report["features"] if r["score"] is not None}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--metrics-file", type=Path, help="also write the scores as a DVC metrics file")
    args = parser.parse_args(argv)
    report = run_drift_report()
    if args.metrics_file:
        write_metrics(report, args.metrics_file)
    print(f"{report['reference_period']}  vs  {report['current_period']}  [{report['engine']}]")
    for r in report["features"]:
        mark = "DRIFT" if r["drifted"] else "ok" if r["score"] is not None else "n/a"
        print(f"  {mark:<6}{r['group']:<15}{r['label']:<45}{r['score']!s:>8}  {r['reference_mean']} -> {r['current_mean']}")
    print(f"drifted share {report['drifted_share']:.0%}, dataset drift: {report['dataset_drift']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
