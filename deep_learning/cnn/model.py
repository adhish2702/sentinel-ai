"""Small residual network over a 12 x 8 touch map."""

from __future__ import annotations

import torch
from torch import nn

from deep_learning.cnn.dataset import GRID, ROLES


class ResidualBlock(nn.Module):
    """Two 3x3 convolutions with a skip connection, as in ResNet."""

    def __init__(self, inputs: int, outputs: int, stride: int = 1) -> None:
        super().__init__()
        self.body = nn.Sequential(
            nn.Conv2d(inputs, outputs, 3, stride=stride, padding=1, bias=False), nn.BatchNorm2d(outputs), nn.ReLU(inplace=True),
            nn.Conv2d(outputs, outputs, 3, padding=1, bias=False), nn.BatchNorm2d(outputs))
        self.skip = (nn.Identity() if stride == 1 and inputs == outputs
                     else nn.Sequential(nn.Conv2d(inputs, outputs, 1, stride=stride, bias=False), nn.BatchNorm2d(outputs)))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.relu(self.body(x) + self.skip(x))


class RoleCNN(nn.Module):
    """Convolutions ignore absolute position, but position is the point here, so two coordinate channels are added.

    The width channel is the distance from the middle of the pitch: left and right are the same role.
    """

    def __init__(self, width: int = 24, dropout: float = 0.35) -> None:
        super().__init__()
        length = torch.linspace(-1, 1, GRID[0]).view(1, 1, -1, 1).expand(1, 1, *GRID)
        side = torch.linspace(-1, 1, GRID[1]).abs().view(1, 1, 1, -1).expand(1, 1, *GRID)
        self.register_buffer("coordinates", torch.cat([length, side], dim=1).clone())
        self.body = nn.Sequential(
            nn.Conv2d(3, width, 3, padding=1, bias=False), nn.BatchNorm2d(width), nn.ReLU(inplace=True),
            ResidualBlock(width, width), ResidualBlock(width, 2 * width, stride=2), ResidualBlock(2 * width, 2 * width, stride=2))
        self.head = nn.Sequential(nn.Flatten(), nn.Dropout(dropout), nn.Linear(2 * width * 3 * 2, len(ROLES)))

    def forward(self, maps: torch.Tensor) -> torch.Tensor:
        """``maps``: (n, 12, 8), already transformed by ``dataset.features``."""
        x = torch.cat([maps.unsqueeze(1), self.coordinates.expand(len(maps), -1, -1, -1)], dim=1)
        return self.head(self.body(x))


def mirrored_probabilities(model: RoleCNN, maps: torch.Tensor) -> torch.Tensor:
    """Average over the map and its left-right mirror, so that the side of the pitch cannot matter."""
    return (torch.softmax(model(maps), dim=1) + torch.softmax(model(maps.flip(2)), dim=1)) / 2
