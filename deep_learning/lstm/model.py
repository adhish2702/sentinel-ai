"""Shared recurrent encoder over both teams' recent matches."""

from __future__ import annotations

import torch
from torch import nn

from deep_learning.lstm.dataset import CONTEXT_FEATURES, STEP_FEATURES

CELLS = {"lstm": nn.LSTM, "gru": nn.GRU}


class FormSequenceModel(nn.Module):
    """The same encoder reads the home and the away sequence, so form means the same thing for both sides."""

    def __init__(self, cell: str, leagues: int, hidden: int = 48, head: int = 48, dropout: float = 0.3) -> None:
        super().__init__()
        self.encoder = CELLS[cell](len(STEP_FEATURES), hidden, batch_first=True)
        self.league = nn.Embedding(leagues + 1, 4)  # the last index stands for a league unseen in training
        self.dropout = nn.Dropout(dropout)
        self.head = nn.Sequential(nn.Linear(2 * hidden + len(CONTEXT_FEATURES) + 4, head), nn.GELU(), nn.Dropout(dropout),
                                  nn.Linear(head, 3))

    def encode(self, steps: torch.Tensor) -> torch.Tensor:
        _, state = self.encoder(steps)
        # sequences are padded at the start, so the final state always follows the latest match
        return (state[0] if isinstance(state, tuple) else state)[-1]

    def forward(self, home: torch.Tensor, away: torch.Tensor, context: torch.Tensor, league: torch.Tensor) -> torch.Tensor:
        both = self.dropout(torch.cat([self.encode(home), self.encode(away)], dim=1))
        return self.head(torch.cat([both, context, self.league(league)], dim=1))
