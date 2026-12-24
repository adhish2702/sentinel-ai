"""Train the player-match autoencoder, compare it with PCA and register it."""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd
import torch
from sklearn.decomposition import PCA
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from torch import nn

from deep_learning.autoencoders.features import (
    ACTIVE,
    FEATURES,
    GROUPS,
    KEYS,
    MIN_MINUTES,
    GroupScaler,
    group_index,
    per_90,
)
from deep_learning.autoencoders.model import PlayerAutoencoder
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

log = logging.getLogger("sentinel.dl.autoencoder")
NAME = "player_autoencoder"
PARAMS = {"hidden": 96, "bottleneck": 8, "noise": 0.3, "learning_rate": 1.5e-3, "weight_decay": 1e-5, "batch_size": 256,
          "epochs": 120, "patience": 12, "seed": 0}
FULL_MATCH_MINUTES = 75.0
REFERENCE_POINTS = 2001


def row_errors(z: np.ndarray, rebuilt: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Mean squared error over the features that apply to the position group."""
    mask = ACTIVE[groups]
    return ((z - rebuilt) ** 2 * mask).sum(axis=1) / mask.sum(axis=1)


def rebuild(model: PlayerAutoencoder, z: np.ndarray, groups: np.ndarray) -> np.ndarray:
    device = next(model.parameters()).device
    model.eval()
    with torch.inference_mode():
        return model(torch.from_numpy(z).to(device), torch.from_numpy(groups).to(device)).cpu().numpy()


def band_of(groups: np.ndarray, minutes: np.ndarray) -> np.ndarray:
    """Errors are ranked among comparable appearances: same position group, and part or (nearly) full match."""
    return groups * 2 + (minutes >= FULL_MATCH_MINUTES)


def reference_quantiles(errors: np.ndarray, bands: np.ndarray) -> list[list[float]]:
    levels = np.linspace(0, 1, REFERENCE_POINTS)
    out = []
    for band in range(2 * len(GROUPS)):
        mine = errors[bands == band]
        out.append([float(v) for v in np.quantile(mine if len(mine) else errors, levels)])
    return out


def swapped_profiles(z: np.ndarray, groups: np.ndarray, rng: np.random.Generator, share: float = 0.3) -> np.ndarray:
    """Synthetic test cases: a third of the features come from another player of the same position group.

    Each value stays realistic on its own; only the combination is wrong.
    """
    out = z.copy()
    for g in range(len(GROUPS)):
        rows, columns = np.flatnonzero(groups == g), np.flatnonzero(ACTIVE[g])
        donors = rng.permutation(rows)
        for row, donor in zip(rows, donors, strict=True):
            chosen = rng.choice(columns, max(1, round(share * len(columns))), replace=False)
            out[row, chosen] = z[donor, chosen]
    return out


def _pca_rebuild(z_train: np.ndarray, g_train: np.ndarray, z: np.ndarray, g: np.ndarray, components: int) -> np.ndarray:
    """One PCA per position group with as many components as the bottleneck."""
    out = np.zeros_like(z)
    for group in range(len(GROUPS)):
        columns = np.flatnonzero(ACTIVE[group])
        model = PCA(n_components=min(components, len(columns) - 1), random_state=0).fit(z_train[g_train == group][:, columns])
        mine = np.flatnonzero(g == group)
        out[np.ix_(mine, columns)] = model.inverse_transform(model.transform(z[mine][:, columns]))
    return out


def train(player_matches: pd.DataFrame | None = None, params: dict | None = None, write: bool = True) -> list[int]:
    """Train, evaluate on held-out players, register, and store the strongest outliers."""
    params = {**PARAMS, **(params or {})}
    if player_matches is None:
        player_matches = pd.read_parquet(get_settings().processed_dir / "player_match_stats.parquet")
    started, device = time.perf_counter(), training_device()
    seed_everything(params["seed"])
    frame = player_matches[player_matches["minutes"] >= MIN_MINUTES].reset_index(drop=True)
    rates, groups, players = per_90(frame), group_index(frame), frame["player_id"].to_numpy()

    # all matches of a player stay on one side, otherwise the test would measure memory of that player
    rest, test = next(GroupShuffleSplit(1, test_size=0.15, random_state=params["seed"]).split(rates, groups=players))
    inner, stop = next(GroupShuffleSplit(1, test_size=0.15, random_state=params["seed"] + 1).split(rest, groups=players[rest]))
    parts = {"train": rest[inner], "validation": rest[stop], "test": test}
    scaler = GroupScaler.fit(rates[parts["train"]], groups[parts["train"]])
    z = scaler.transform(rates, groups)

    model = PlayerAutoencoder(params["hidden"], params["bottleneck"], params["noise"]).to(device)
    optimiser = torch.optim.AdamW(model.parameters(), lr=params["learning_rate"], weight_decay=params["weight_decay"])
    generator = torch.Generator().manual_seed(params["seed"])
    x, g, mask = (torch.from_numpy(a).to(device) for a in (z, groups, ACTIVE[groups].astype(np.float32)))
    indices = {k: torch.from_numpy(v).to(device) for k, v in parts.items()}

    def loss_of(index: torch.Tensor) -> torch.Tensor:
        error = (model(x[index], g[index]) - x[index]) ** 2 * mask[index]
        return (error.sum(dim=1) / mask[index].sum(dim=1)).mean()

    with tracked_run("player-autoencoder", model=NAME, tags={"framework": "pytorch"}) as run:
        run.params({**params, "device": str(device), "features": len(KEYS), "rows": {k: len(v) for k, v in parts.items()}})

        def epoch(_: int) -> float:
            total = 0.0
            for chunk in batches(len(parts["train"]), params["batch_size"], generator, device):
                optimiser.zero_grad()
                loss = loss_of(indices["train"][chunk])
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimiser.step()
                total += float(loss.detach()) * len(chunk)
            return total / len(parts["train"])

        summary = fit(model, epoch, lambda: float(loss_of(indices["validation"])), epochs=params["epochs"],
                      patience=params["patience"],
                      log=lambda n, a, b: run.metrics({"train_loss": a, "val_loss": b}, step=n))

        z_test, g_test = z[test], groups[test]
        errors = row_errors(z_test, rebuild(model, z_test, g_test), g_test)
        swapped = swapped_profiles(z_test, g_test, np.random.default_rng(params["seed"]))
        z_train, g_train = z[parts["train"]], groups[parts["train"]]
        pca = row_errors(z_test, _pca_rebuild(z_train, g_train, z_test, g_test, params["bottleneck"]), g_test)
        truth = np.r_[np.zeros(len(test)), np.ones(len(test))]

        def detection(scores_real: np.ndarray, scores_swapped: np.ndarray) -> float:
            return float(roc_auc_score(truth, np.r_[scores_real, scores_swapped]))

        def distance(values: np.ndarray) -> np.ndarray:
            return row_errors(values, np.zeros_like(values), g_test)

        metrics = {
            "test_mse": errors.mean(), "baseline_mse": distance(z_test).mean(), "pca_mse": pca.mean(),
            "variance_explained": 1 - errors.mean() / distance(z_test).mean(),
            "pca_variance_explained": 1 - pca.mean() / distance(z_test).mean(),
            "swap_test_auc": detection(errors, row_errors(swapped, rebuild(model, swapped, g_test), g_test)),
            "baseline_swap_test_auc": detection(distance(z_test), distance(swapped)),
            "pca_swap_test_auc": detection(pca, row_errors(swapped, _pca_rebuild(z_train, g_train, swapped, g_test, params["bottleneck"]), g_test)),
        }
        metrics = {k: round(float(v), 5) for k, v in metrics.items()} | {"test_rows": len(test)}
        everything = row_errors(z, rebuild(model, z, groups), groups)
        quantiles = reference_quantiles(everything, band_of(groups, frame["minutes"].to_numpy()))
        report = {
            "split": "By player: about 72% training, 13% early stopping, 15% test.",
            "features": [{"key": f.key, "label": f.label} for f in FEATURES],
            "swap_test": "Real test performances against copies in which 30% of the values come from another player of the same "
                         "position group. AUC 0.5 is guessing. There are no labelled anomalies, so this is a synthetic check.",
            "error_by_group": {name: round(float(errors[g_test == i].mean()), 4) for i, name in enumerate(GROUPS)},
            "learning_curve": summary["history"], "best_epoch": summary["best_epoch"], "parameters": parameter_count(model),
        }
        run.metrics({"test": metrics, "fit_seconds": time.perf_counter() - started})
        run.report(report)
        version = new_version()
        save_artifact({"config": {k: params[k] for k in ("hidden", "bottleneck", "noise")}, "features": KEYS, "scaler": scaler.to_dict(),
                       "quantiles": quantiles, "state_dict": cpu_state(model)}, artifact_dir(NAME, version) / ARTIFACT)
        model_id = register(name=NAME, version=version, algorithm="Denoising autoencoder", task="anomaly", metrics=metrics,
                            params={**params, "device": str(device), "min_minutes": MIN_MINUTES}, report=report,
                            artifact_name=ARTIFACT, mlflow_run_id=run.run_id)
    log.info("player_autoencoder %s registered: %s", version, metrics)
    if write:
        from deep_learning.autoencoders.detect import run as store_anomalies

        store_anomalies()
    return [model_id]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    train()
