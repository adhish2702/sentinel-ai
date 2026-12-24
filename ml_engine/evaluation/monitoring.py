"""Month by month accuracy of the active match outcome model on matches it was never fitted on."""

from __future__ import annotations

import pandas as pd

from ml_engine.evaluation.metrics import RESULT_CODES, match_log_losses
from shared.registry import active_version, artifact_path


def performance_by_month(predictions: pd.DataFrame, months: int = 24) -> list[dict]:
    """``api.PerformancePoint`` rows, oldest first. ``predictions`` is the stored test period."""
    y = predictions["result"].map(RESULT_CODES).to_numpy()
    p = predictions[["p_home", "p_draw", "p_away"]].to_numpy(float)
    elo = predictions[["elo_home", "elo_draw", "elo_away"]].to_numpy(float)
    table = pd.DataFrame({
        "period": pd.to_datetime(predictions["date"]).dt.strftime("%Y-%m").to_numpy(), "loss": match_log_losses(y, p),
        "right": p.argmax(axis=1) == y, "baseline": match_log_losses(y, elo),
    }).groupby("period").agg(matches=("loss", "size"), log_loss=("loss", "mean"), accuracy=("right", "mean"),
                             baseline_log_loss=("baseline", "mean"))
    return [{"period": period, "matches": int(row.matches), "log_loss": round(float(row.log_loss), 4),
             "accuracy": round(float(row.accuracy), 4), "baseline_log_loss": round(float(row.baseline_log_loss), 4)}
            for period, row in table.tail(months).iterrows()]


def monthly_performance(months: int = 24) -> list[dict]:
    """Walk-forward results of the active model on the untouched test period.

    Every prediction was made with features from earlier days only and with model weights from before
    the test period. The baseline uses the Elo rating gap alone on the same matches.
    """
    from ml_engine.training.match_outcome import TEST_PREDICTIONS_FILE

    row = active_version("match_outcome")
    return performance_by_month(pd.read_parquet(artifact_path(row).parent / TEST_PREDICTIONS_FILE), months)


__all__ = ["monthly_performance", "performance_by_month"]
