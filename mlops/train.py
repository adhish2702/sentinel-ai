"""Run the training pipelines in dependency order.

Usage: python -m mlops.train --pipeline all|match_outcome|xg|players|anomaly|deep [--metrics-file PATH]

This is the only entry point that trains: the command line, DVC and the job worker all go through
``run_pipeline``. Every stage logs its own MLflow run and registers its own models, so a failed
stage never invalidates the ones before it. Independent stages keep running after a failure, and
the error raised at the end says what failed, what was skipped and what was registered.
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib
import json
import logging
import math
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("sentinel.train")

ProgressCallback = Callable[[float, str], None]


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    target: str  # "package.module:function", imported only when the stage starts
    weight: float  # rough share of the total time, used for the progress bar only
    needs: tuple[str, ...] = ()  # stages that must not have failed earlier in the same run


STAGES: tuple[Stage, ...] = (
    Stage("match_outcome", "Match outcome", "ml_engine.training.match_outcome:train", 4),
    Stage("xg", "Expected goals", "ml_engine.training.xg:train", 2),
    Stage("players", "Player profiles", "recommendation_engine.training:train", 1),
    Stage("anomaly", "Anomaly detection", "ml_engine.anomaly.detect:run", 1),
    Stage("deep_sequence", "Form sequence network", "deep_learning.lstm.train:train", 3),
    # writes role probabilities into the player_profiles rows that the players stage creates
    Stage("deep_roles", "Playing role network", "deep_learning.cnn.train:train", 2, needs=("players",)),
    Stage("deep_autoencoder", "Player autoencoder", "deep_learning.autoencoders.train:train", 2),
)

PIPELINES: dict[str, tuple[str, ...]] = {
    "match_outcome": ("match_outcome",),
    "xg": ("xg",),
    "players": ("players",),
    "anomaly": ("anomaly",),
    "deep": ("deep_sequence", "deep_roles", "deep_autoencoder"),
    "all": tuple(stage.key for stage in STAGES),
}


class PipelineError(RuntimeError):
    """At least one stage failed. ``summary`` still lists the models that were registered."""

    def __init__(self, summary: dict) -> None:
        self.summary = summary
        failed = [s for s in summary["stages"] if s["status"] == "failed"]
        skipped = [s["label"] for s in summary["stages"] if s["status"] == "skipped"]
        parts = [f"{len(failed)} of {len(summary['stages'])} training stages failed: "
                 + "; ".join(f"{s['label']} ({s['error']})" for s in failed)]
        if skipped:
            parts.append("Skipped because they depend on a failed stage: " + ", ".join(skipped))
        super().__init__(". ".join(parts))


def stages_for(name: str) -> list[Stage]:
    if name not in PIPELINES:
        raise ValueError(f"Unknown pipeline '{name}'. Choose one of: {', '.join(PIPELINES)}")
    return [stage for stage in STAGES if stage.key in PIPELINES[name]]


def _call(target: str) -> list[int]:
    module_name, function_name = target.split(":")
    result = getattr(importlib.import_module(module_name), function_name)()
    if isinstance(result, dict):
        result = list(result.values())
    ids = result if isinstance(result, (list, tuple, set)) else [result]
    if not ids or not all(isinstance(i, int) for i in ids):
        raise TypeError(f"{target} must return the registered model ids, got {result!r}")
    return list(ids)


def describe_models(ids: list[int]) -> list[dict]:
    from sqlalchemy import select

    from shared.db import session_scope
    from shared.db.models import ModelVersion

    with session_scope() as session:
        rows = session.scalars(select(ModelVersion).where(ModelVersion.id.in_(ids)).order_by(ModelVersion.id)).all()
        return [{"id": r.id, "name": r.name, "version": r.version, "algorithm": r.algorithm, "metrics": r.metrics,
                 "data_version": r.data_version, "is_active": r.is_active} for r in rows]


def run_pipeline(name: str, on_progress: ProgressCallback | None = None) -> dict:
    """Train every stage of ``name``. Raises ``PipelineError`` if any stage failed.

    ``on_progress(fraction, message)`` may raise to stop the run between stages: the exception
    propagates unchanged, which is how the job worker cancels.
    """
    stages = stages_for(name)
    report = on_progress or (lambda fraction, message: None)
    total, done = sum(stage.weight for stage in stages), 0.0
    started, results, ids = time.perf_counter(), [], []
    unusable: set[str] = set()
    summary = {"pipeline": name, "started_at": dt.datetime.now(dt.UTC).isoformat()}

    for position, stage in enumerate(stages, 1):
        report(done / total, f"{stage.label} ({position} of {len(stages)})")
        entry = {"key": stage.key, "label": stage.label, "status": "succeeded", "seconds": 0.0,
                 "model_ids": [], "error": None}
        blocked = unusable.intersection(stage.needs)
        if blocked:
            entry["status"], entry["error"] = "skipped", f"needs {', '.join(sorted(blocked))}"
            unusable.add(stage.key)
            log.warning("%s skipped: %s", stage.key, entry["error"])
        else:
            begin = time.perf_counter()
            try:
                entry["model_ids"] = _call(stage.target)
                ids += entry["model_ids"]
            except Exception as exc:  # recorded, and raised as PipelineError after the other stages
                entry["status"], entry["error"] = "failed", f"{type(exc).__name__}: {exc}"
                unusable.add(stage.key)
                log.exception("%s failed", stage.key)
            entry["seconds"] = round(time.perf_counter() - begin, 1)
        results.append(entry)
        done += stage.weight

    summary |= {"seconds": round(time.perf_counter() - started, 1), "stages": results,
                "models": describe_models(ids) if ids else []}
    if any(entry["status"] == "failed" for entry in results):
        raise PipelineError(summary)
    report(1.0, f"Trained {len(ids)} model{'' if len(ids) == 1 else 's'}")
    return summary


def _numbers(values: dict, prefix: str = "") -> dict[str, float]:
    out: dict[str, float] = {}
    for key, value in values.items():
        if isinstance(value, dict):
            out |= _numbers(value, f"{prefix}{key}.")
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            out[f"{prefix}{key}"] = value
    return out


def write_metrics(summary: dict, path: Path) -> None:
    """Small JSON file that DVC tracks as a metric, so that ``dvc metrics diff`` compares commits."""
    payload = {"pipeline": summary["pipeline"], "models": {
        m["name"]: {"version": m["version"], "algorithm": m["algorithm"], "data_version": m["data_version"],
                    "metrics": _numbers(m["metrics"])} for m in summary["models"]}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _print_summary(summary: dict) -> None:
    print(f"\nPipeline {summary['pipeline']}: {summary['seconds']} s")
    for s in summary["stages"]:
        print(f"  {s['status']:<9} {s['label']:<24} {s['seconds']:>7.1f} s  {s['error'] or ''}")
    for m in summary["models"]:
        numbers = list(_numbers(m["metrics"]).items())[:4]
        print(f"  registered #{m['id']} {m['name']} {m['version']} ({m['algorithm']}) "
              + ", ".join(f"{k}={v:.4g}" for k, v in numbers))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pipeline", choices=list(PIPELINES), default="all")
    parser.add_argument("--metrics-file", type=Path, help="write the metrics of the registered models as JSON")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        summary = run_pipeline(args.pipeline, lambda f, message: log.info("[%3.0f%%] %s", f * 100, message))
    except PipelineError as exc:
        _print_summary(exc.summary)
        print(f"\n{exc}", file=sys.stderr)
        return 1
    if args.metrics_file:
        write_metrics(summary, args.metrics_file)
    _print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
