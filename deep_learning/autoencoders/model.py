"""Denoising autoencoder for one player appearance."""

from __future__ import annotations

import torch
from torch import nn

from deep_learning.autoencoders.features import GROUPS, KEYS


class PlayerAutoencoder(nn.Module):
    """Squeezes a performance through a few numbers. What it cannot rebuild is a combination it rarely saw.

    The position group is given to both halves, so the bottleneck is spent on the performance, not on the position.
    """

    def __init__(self, hidden: int = 96, bottleneck: int = 8, noise: float = 0.3) -> None:
        super().__init__()
        self.noise = noise
        self.encoder = nn.Sequential(nn.Linear(len(KEYS) + len(GROUPS), hidden), nn.GELU(), nn.Linear(hidden, hidden // 2),
                                     nn.GELU(), nn.Linear(hidden // 2, bottleneck))
        self.decoder = nn.Sequential(nn.Linear(bottleneck + len(GROUPS), hidden // 2), nn.GELU(), nn.Linear(hidden // 2, hidden),
                                     nn.GELU(), nn.Linear(hidden, len(KEYS)))

    def forward(self, z: torch.Tensor, group: torch.Tensor) -> torch.Tensor:
        position = nn.functional.one_hot(group, len(GROUPS)).to(z.dtype)
        noisy = z + self.noise * torch.randn_like(z) * (z != 0) if self.training else z
        return self.decoder(torch.cat([self.encoder(torch.cat([noisy, position], dim=1)), position], dim=1))
