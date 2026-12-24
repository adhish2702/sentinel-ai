"""Train the form sequence model: LSTM against GRU, several seeds each, chosen on validation seasons only."""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torch import nn

from deep_learning.common import (
    ARTIFACT,
    batches,
    cpu_state,
    fit,
    parameter_count,
    save_artifact,
    seed_everything,
    training_device,
)
from deep_learning.lstm.dataset import (
    CONTEXT_FEATURES,
    MAX_SEQUENCE,
    STEP_FEATURES,
    TRAIN_UNTIL,
    VALIDATION_UNTIL,
    Scaler,
    SequenceData,
    build_sequences,
    split_masks,
)
from deep_learning.lstm.model import CELLS, FormSequenceModel
from ml_engine.evaluation.metrics import baseline_metrics, match_log_losses, outcome_metrics, paired_bootstrap
from shared.config import get_settings
from shared.registry import artifact_dir, new_version, register
from shared.tracking import tracked_run

log = logging.getLogger("sentinel.dl.form")
NAME = "form_sequence"
PARAMS = {"hidden": 48, "head": 48, "dropout": 0.35, "sequence_length": 12, "learning_rate": 1.5e-3, "weight_decay": 2e-3,
          "batch_size": 256, "epochs": 60, "patience": 8, "seeds": (0, 1, 2)}


def tensors(data: SequenceData, scaler: Scaler, leagues: list[int], length: int, device: torch.device) -> tuple:
    index = {c: i for i, c in enumerate(leagues)}
    league = np.array([index.get(int(c), len(leagues)) for c in data.competition])
    arrays = (scaler.steps(data.home[:, -length:]), scaler.steps(data.away[:, -length:]), scaler.context(data.context), league)
    return tuple(torch.from_numpy(a).to(device) for a in arrays)


def predict(model: nn.Module, inputs: tuple) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        return torch.softmax(model(*inputs).double(), dim=1).cpu().numpy()


def _train_one(cell: str, seed: int, params: dict, train: tuple, y: torch.Tensor, validation: tuple, y_val: torch.Tensor,
               leagues: int, device: torch.device, run=None) -> tuple[nn.Module, dict]:
    seed_everything(seed)
    model = FormSequenceModel(cell, leagues, params["hidden"], params["head"], params["dropout"]).to(device)
    optimiser = torch.optim.AdamW(model.parameters(), lr=params["learning_rate"], weight_decay=params["weight_decay"])
    generator, loss_function = torch.Generator().manual_seed(seed), nn.CrossEntropyLoss()

    def epoch(_: int) -> float:
        total = 0.0
        for index in batches(len(y), params["batch_size"], generator, device):
            optimiser.zero_grad()
            loss = loss_function(model(*(t[index] for t in train)), y[index])
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimiser.step()
            total += float(loss.detach()) * len(index)
        return total / len(y)

    def track(number: int, train_loss: float, val_loss: float) -> None:
        if run:
            run.metrics({f"{cell}_seed{seed}_train_loss": train_loss, f"{cell}_seed{seed}_val_loss": val_loss}, step=number)

    summary = fit(model, epoch, lambda: float(loss_function(model(*validation), y_val)), epochs=params["epochs"],
                  patience=params["patience"], log=track)
    return model, summary


def _elo_reference(parts: dict[str, SequenceData]) -> np.ndarray:
    """Logistic regression on the Elo gap alone: shows how much the sequences add to team strength."""
    column = CONTEXT_FEATURES.index("elo_gap")
    model = make_pipeline(StandardScaler(), LogisticRegression(C=1.0))
    model.fit(parts["train"].context[:, [column]], parts["train"].y)
    return model.predict_proba(parts["test"].context[:, [column]])


def train(matches: pd.DataFrame | None = None, params: dict | None = None) -> list[int]:
    """Train, evaluate on the untouched test seasons, register. Returns the registered model ids."""
    params = {**PARAMS, **(params or {})}
    if matches is None:
        matches = pd.read_parquet(get_settings().processed_dir / "matches.parquet")
    started, device = time.perf_counter(), training_device()
    data = build_sequences(matches)
    parts = {name: data.part(mask) for name, mask in split_masks(data.season).items()}
    scaler, leagues = Scaler.fit(parts["train"]), sorted({int(c) for c in parts["train"].competition})
    inputs = {k: tensors(p, scaler, leagues, params["sequence_length"], device) for k, p in parts.items()}
    y = {k: torch.from_numpy(p.y).to(device) for k, p in parts.items()}

    with tracked_run("form-sequence", model=NAME, tags={"framework": "pytorch"}) as run:
        run.params({**params, "device": str(device), "train_until": TRAIN_UNTIL, "validation_until": VALIDATION_UNTIL,
                    "rows": {k: len(p) for k, p in parts.items()}})
        results = {}
        for cell in CELLS:
            models, summaries = [], []
            for seed in params["seeds"]:
                model, summary = _train_one(cell, seed, params, inputs["train"], y["train"], inputs["validation"],
                                            y["validation"], len(leagues), device, run)
                models.append(model)
                summaries.append(summary)
            probabilities = {k: np.mean([predict(m, inputs[k]) for m in models], axis=0) for k in ("validation", "test")}
            results[cell] = {"models": models, "summaries": summaries, "probabilities": probabilities,
                             "validation": outcome_metrics(parts["validation"].y, probabilities["validation"])}
            log.info("%s: validation log loss %.4f", cell, results[cell]["validation"]["log_loss"])
        chosen = min(results, key=lambda c: results[c]["validation"]["log_loss"])

        # the test period is read once, after the choice above
        truth = parts["test"].y
        test = {cell: outcome_metrics(truth, r["probabilities"]["test"]) for cell, r in results.items()}
        prior = np.bincount(parts["train"].y, minlength=3) / len(parts["train"])
        prior_p, elo_p = np.tile(prior, (len(truth), 1)), _elo_reference(parts)
        baselines = [baseline_metrics("Class prior", truth, prior_p, "Outcome frequencies of the training seasons."),
                     baseline_metrics("Elo gap only", truth, elo_p, "Logistic regression on the current Elo rating gap.")]
        best = results[chosen]["probabilities"]["test"]
        losses = match_log_losses(truth, best)
        comparison = {
            "class_prior": paired_bootstrap(losses, match_log_losses(truth, prior_p)),
            "elo_gap_only": paired_bootstrap(losses, match_log_losses(truth, elo_p)),
        }
        headline = ("log_loss", "brier", "accuracy", "f1_macro", "precision_macro", "recall_macro", "roc_auc_ovr", "ece")
        metrics = {k: round(test[chosen][k], 5) for k in headline}
        metrics |= {"baseline_log_loss": round(baselines[0]["log_loss"], 5), "elo_only_log_loss": round(baselines[1]["log_loss"], 5),
                    "validation_log_loss": round(results[chosen]["validation"]["log_loss"], 5), "test_matches": len(truth)}
        report = {
            "split": {"train": f"up to {TRAIN_UNTIL}", "validation": f"up to {VALIDATION_UNTIL}", "test": "later seasons",
                      "rows": {k: len(p) for k, p in parts.items()}},
            "variants": [{"cell": cell, "parameters": parameter_count(r["models"][0]), "chosen": cell == chosen,
                          "validation_log_loss_per_seed": [round(s["best_val_loss"], 5) for s in r["summaries"]],
                          "validation_log_loss": round(r["validation"]["log_loss"], 5),
                          "test": {k: round(test[cell][k], 5) for k in headline}} for cell, r in results.items()],
            "baselines": baselines, "difference_from_baselines": comparison, "test": test[chosen],
            "learning_curves": {f"{cell}_seed{seed}": s["history"] for cell, r in results.items()
                                for seed, s in zip(params["seeds"], r["summaries"], strict=True)},
            "features": {"per_match": list(STEP_FEATURES), "fixture": list(CONTEXT_FEATURES)},
        }
        run.metrics({"test": metrics, "fit_seconds": time.perf_counter() - started})
        run.report(report)

        version = new_version()
        config = {"cell": chosen, "hidden": params["hidden"], "head": params["head"], "dropout": params["dropout"],
                  "sequence_length": params["sequence_length"], "max_sequence": MAX_SEQUENCE}
        save_artifact({"config": config, "scaler": scaler.to_dict(), "leagues": leagues,
                       "state_dicts": [cpu_state(m) for m in results[chosen]["models"]]},
                      artifact_dir(NAME, version) / ARTIFACT)
        model_id = register(name=NAME, version=version, algorithm=f"{chosen.upper()} ({len(params['seeds'])}-seed average)",
                            task="classification", metrics=metrics, params={**params, "cell": chosen, "device": str(device)},
                            report=report, artifact_name=ARTIFACT, mlflow_run_id=run.run_id)
    log.info("form_sequence %s registered: test log loss %.4f (prior %.4f)", version, metrics["log_loss"],
             metrics["baseline_log_loss"])
    return [model_id]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    train()
