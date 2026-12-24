"""Train the role network with player-grouped cross-validation.

Five networks are trained, each blind to one fifth of the players. Reported metrics and the probabilities
stored for a player always come from the network that has never seen that player; otherwise a network
could simply remember the listed position, and unusual roles would never show up.
"""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, log_loss, precision_recall_fscore_support
from torch import nn

from deep_learning.cnn.dataset import MIN_MINUTES, ROLES, augment, eligible, features, player_folds
from deep_learning.cnn.model import RoleCNN, mirrored_probabilities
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
from shared.config import get_settings
from shared.registry import artifact_dir, new_version, register
from shared.tracking import tracked_run

log = logging.getLogger("sentinel.dl.roles")
NAME = "role_cnn"
PARAMS = {"width": 24, "dropout": 0.35, "learning_rate": 2e-3, "weight_decay": 1e-2, "batch_size": 128, "epochs": 90,
          "patience": 15, "folds": 5, "seed": 0, "label_smoothing": 0.05, "min_minutes": MIN_MINUTES}


def _train_fold(fold: int, folds: np.ndarray, grids: np.ndarray, roles: np.ndarray, touches: np.ndarray, params: dict,
                device: torch.device, run=None) -> tuple[RoleCNN, dict]:
    """Fold ``fold`` is held out completely. The next fold decides when to stop."""
    stop_fold = (fold + 1) % params["folds"]
    train, validation = np.flatnonzero((folds != fold) & (folds != stop_fold)), np.flatnonzero(folds == stop_fold)
    seed_everything(params["seed"] + fold)
    rng, generator = np.random.default_rng(params["seed"] + fold), torch.Generator().manual_seed(params["seed"] + fold)
    model = RoleCNN(params["width"], params["dropout"]).to(device)
    counts = np.bincount(roles[train], minlength=len(ROLES))
    # square root: rare roles count for more without drowning the common ones
    weight = torch.tensor(np.sqrt(counts.mean() / np.maximum(counts, 1)), dtype=torch.float32, device=device)
    loss_function = nn.CrossEntropyLoss(weight=weight, label_smoothing=params["label_smoothing"])
    optimiser = torch.optim.AdamW(model.parameters(), lr=params["learning_rate"], weight_decay=params["weight_decay"])
    steps = max(1, int(np.ceil(len(train) / params["batch_size"])))
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimiser, params["learning_rate"], total_steps=steps * params["epochs"])
    y, x_val = torch.from_numpy(roles).to(device), torch.from_numpy(features(grids[validation])).to(device)

    def epoch(_: int) -> float:
        total = 0.0
        x = torch.from_numpy(features(augment(grids[train], touches[train], rng))).to(device)
        target = y[torch.from_numpy(train).to(device)]
        for index in batches(len(train), params["batch_size"], generator, device):
            optimiser.zero_grad()
            loss = loss_function(model(x[index]), target[index])
            loss.backward()
            optimiser.step()
            schedule.step()
            total += float(loss.detach()) * len(index)
        return total / len(train)

    def validate() -> float:
        p = mirrored_probabilities(model, x_val).double().cpu().numpy()
        return float(log_loss(roles[validation], p / p.sum(axis=1, keepdims=True), labels=range(len(ROLES))))

    def track(number: int, train_loss: float, val_loss: float) -> None:
        if run:
            run.metrics({f"fold{fold}_train_loss": train_loss, f"fold{fold}_val_loss": val_loss}, step=number)

    return model, fit(model, epoch, validate, epochs=params["epochs"], patience=params["patience"], log=track)


def predict(model: RoleCNN, grids: np.ndarray, device: torch.device) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        p = mirrored_probabilities(model, torch.from_numpy(features(grids)).to(device)).double().cpu().numpy()
    return p / p.sum(axis=1, keepdims=True)


def evaluate(roles: np.ndarray, p: np.ndarray) -> dict:
    top = p.argmax(axis=1)
    second = np.argsort(p, axis=1)[:, -2]
    return {"log_loss": float(log_loss(roles, p, labels=range(len(ROLES)))), "accuracy": float(accuracy_score(roles, top)),
            "top2_accuracy": float(np.mean((top == roles) | (second == roles))),
            "f1_macro": float(f1_score(roles, top, average="macro", labels=range(len(ROLES)), zero_division=0))}


def _baselines(folds: np.ndarray, grids: np.ndarray, roles: np.ndarray) -> dict[str, np.ndarray]:
    """Same folds as the network: class frequencies, and a linear model on the flattened, side-folded map."""
    folded = features((grids + grids[:, :, ::-1]) / 2)[:, :, :4].reshape(len(grids), -1)
    prior, linear = np.zeros((len(roles), len(ROLES))), np.zeros((len(roles), len(ROLES)))
    for fold in np.unique(folds):
        held, rest = folds == fold, folds != fold
        prior[held] = np.bincount(roles[rest], minlength=len(ROLES)) / rest.sum()
        model = LogisticRegression(C=0.3, max_iter=3000).fit(folded[rest], roles[rest])
        linear[np.ix_(held, model.classes_)] = model.predict_proba(folded[held])
    return {"Role frequencies": prior, "Logistic regression": linear}


def train(season_stats: pd.DataFrame | None = None, params: dict | None = None, write: bool = True) -> list[int]:
    """Train, evaluate, register, and store role probabilities for existing player profiles."""
    params = {**PARAMS, **(params or {})}
    if season_stats is None:
        season_stats = pd.read_parquet(get_settings().processed_dir / "player_season_stats.parquet")
    started, device = time.perf_counter(), training_device()
    frame, grids, roles = eligible(season_stats, params["min_minutes"])
    players, touches = frame["player_id"].to_numpy(), frame["touches"].to_numpy(dtype=float)
    folds = player_folds(roles, players, params["folds"], params["seed"])

    with tracked_run("role-cnn", model=NAME, tags={"framework": "pytorch"}) as run:
        run.params({**params, "device": str(device), "rows": len(frame), "players": len(np.unique(players))})
        models, summaries, held_out = [], [], np.zeros((len(roles), len(ROLES)))
        for fold in range(params["folds"]):
            model, summary = _train_fold(fold, folds, grids, roles, touches, params, device, run)
            held_out[folds == fold] = predict(model, grids[folds == fold], device)
            models.append(model)
            summaries.append(summary)
        scores = evaluate(roles, held_out)
        baselines = {name: evaluate(roles, p) for name, p in _baselines(folds, grids, roles).items()}
        precision, recall, f1, support = precision_recall_fscore_support(
            roles, held_out.argmax(axis=1), labels=range(len(ROLES)), zero_division=0)
        metrics = {k: round(v, 5) for k, v in scores.items()}
        metrics |= {"baseline_log_loss": round(baselines["Role frequencies"]["log_loss"], 5),
                    "baseline_accuracy": round(baselines["Role frequencies"]["accuracy"], 5),
                    "logistic_log_loss": round(baselines["Logistic regression"]["log_loss"], 5),
                    "logistic_accuracy": round(baselines["Logistic regression"]["accuracy"], 5), "player_seasons": len(frame)}
        report = {
            "split": f"{params['folds']}-fold cross-validation grouped by player. Every score is for players the network never saw.",
            "roles": list(ROLES), "confusion_matrix": confusion_matrix(roles, held_out.argmax(axis=1), labels=range(len(ROLES))).tolist(),
            "per_role": {name: {"precision": round(float(precision[i]), 4), "recall": round(float(recall[i]), 4),
                                "f1": round(float(f1[i]), 4), "support": int(support[i])} for i, name in enumerate(ROLES)},
            "baselines": baselines, "learning_curves": {f"fold{i}": s["history"] for i, s in enumerate(summaries)},
            "parameters": parameter_count(models[0]),
        }
        run.metrics({"cv": metrics, "fit_seconds": time.perf_counter() - started})
        run.report(report)
        version = new_version()
        # player ids are StatsBomb ids, so this mapping survives a reload of the database
        fold_of_player = {int(p): int(f) for p, f in zip(players, folds, strict=True)}
        save_artifact({"config": {"width": params["width"], "dropout": params["dropout"], "min_minutes": params["min_minutes"]},
                       "roles": list(ROLES), "fold_of_player": fold_of_player, "state_dicts": [cpu_state(m) for m in models]},
                      artifact_dir(NAME, version) / ARTIFACT)
        model_id = register(name=NAME, version=version, algorithm=f"Residual CNN ({params['folds']}-fold ensemble)",
                            task="classification", metrics=metrics, params={**params, "device": str(device)}, report=report,
                            artifact_name=ARTIFACT, mlflow_run_id=run.run_id)
    log.info("role_cnn %s registered: accuracy %.3f (linear %.3f, majority %.3f)", version, metrics["accuracy"],
             metrics["logistic_accuracy"], metrics["baseline_accuracy"])
    if write:
        from deep_learning.cnn.predict import write_role_probabilities

        write_role_probabilities()
    return [model_id]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    train()
