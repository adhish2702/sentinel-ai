"""Shared training plumbing: seeds, device, early stopping and artifact files."""

from __future__ import annotations

import copy
import random
from collections.abc import Callable
from pathlib import Path

import numpy as np
import torch
from torch import nn

ARTIFACT = "model.pt"


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def training_device() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def save_artifact(payload: dict, path: Path) -> None:
    """``payload`` may hold tensors and plain Python values only, so that it loads with ``weights_only=True``."""
    torch.save(payload, path)


def load_artifact(path: Path) -> dict:
    return torch.load(path, map_location="cpu", weights_only=True)


def cpu_state(model: nn.Module) -> dict[str, torch.Tensor]:
    return {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}


def parameter_count(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())


def fit(model: nn.Module, train_epoch: Callable[[int], float], validate: Callable[[], float], *, epochs: int,
        patience: int, log: Callable[[int, float, float], None] | None = None) -> dict:
    """Train until the validation loss stops improving, then restore the best weights."""
    best, best_state, best_epoch, history = float("inf"), copy.deepcopy(model.state_dict()), 0, []
    for epoch in range(1, epochs + 1):
        model.train()
        train_loss = train_epoch(epoch)
        model.eval()
        with torch.no_grad():
            loss = validate()
        history.append({"epoch": epoch, "train_loss": round(train_loss, 5), "val_loss": round(loss, 5)})
        if log:
            log(epoch, train_loss, loss)
        if loss < best - 1e-5:
            best, best_epoch, best_state = loss, epoch, copy.deepcopy(model.state_dict())
        elif epoch - best_epoch >= patience:
            break
    model.load_state_dict(best_state)
    model.eval()
    return {"best_val_loss": best, "best_epoch": best_epoch, "epochs_run": len(history), "history": history}


def batches(n: int, size: int, generator: torch.Generator, device: torch.device) -> list[torch.Tensor]:
    """Shuffled index batches. The data sets fit in memory, so a DataLoader would only add overhead."""
    return [chunk.to(device) for chunk in torch.randperm(n, generator=generator).split(size)]
