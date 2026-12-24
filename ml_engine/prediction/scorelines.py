"""Scoreline probabilities from two Poisson rates, with the Dixon-Coles low-score correction."""

from __future__ import annotations

import numpy as np

MAX_GOALS = 10


def score_matrix(home_rate: float, away_rate: float, rho: float = 0.0, max_goals: int = MAX_GOALS) -> np.ndarray:
    """``matrix[h, a]`` = chance of the score h-a. Sums to one over 0..max_goals."""
    goals = np.arange(max_goals + 1)
    log_factorial = np.concatenate([[0.0], np.cumsum(np.log(goals[1:]))])
    home = np.exp(goals * np.log(home_rate) - home_rate - log_factorial)
    away = np.exp(goals * np.log(away_rate) - away_rate - log_factorial)
    matrix = np.outer(home, away)
    # Dixon and Coles (1997): 0-0, 1-0, 0-1 and 1-1 are not independent in real football
    matrix[0, 0] *= max(1e-6, 1 - home_rate * away_rate * rho)
    matrix[0, 1] *= max(1e-6, 1 + home_rate * rho)
    matrix[1, 0] *= max(1e-6, 1 + away_rate * rho)
    matrix[1, 1] *= max(1e-6, 1 - rho)
    return matrix / matrix.sum()


def outcome_probabilities(matrix: np.ndarray) -> np.ndarray:
    """Home, draw and away probabilities implied by a score matrix."""
    return np.array([np.tril(matrix, -1).sum(), np.trace(matrix), np.triu(matrix, 1).sum()])


def reconcile(matrix: np.ndarray, outcome: np.ndarray) -> np.ndarray:
    """Rescale home-win, draw and away-win cells so the matrix agrees with ``outcome``.

    Within each result the relative likelihood of scorelines is unchanged.
    """
    factors = np.asarray(outcome, dtype=float) / outcome_probabilities(matrix)
    size = matrix.shape[0]
    rows, columns = np.indices((size, size))
    scale = np.where(rows > columns, factors[0], np.where(rows == columns, factors[1], factors[2]))
    adjusted = matrix * scale
    return adjusted / adjusted.sum()


def expected_goals(matrix: np.ndarray) -> tuple[float, float]:
    goals = np.arange(matrix.shape[0])
    return float(matrix.sum(axis=1) @ goals), float(matrix.sum(axis=0) @ goals)


def top_scorelines(matrix: np.ndarray, count: int = 6) -> list[dict]:
    order = np.argsort(matrix, axis=None)[::-1][:count]
    return [{"home": int(h), "away": int(a), "probability": float(matrix[h, a])}
            for h, a in (np.unravel_index(i, matrix.shape) for i in order)]
