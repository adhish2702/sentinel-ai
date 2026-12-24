"""Player similarity, ranking, hidden value and score explanations.

Player ids are ``player_season_stats.id``. Functions raise ``ModelNotTrained`` before the first
training run, ``LookupError`` for an unknown id and ``ValueError`` for an invalid request.
"""

from __future__ import annotations

from typing import Any

__all__ = ["cluster_map", "explain_score", "hidden_value_players", "rank_players", "similar_players"]


def __getattr__(name: str) -> Any:
    # imported on first use: training imports ``recommendation_engine.scoring`` without the service
    if name in __all__:
        from recommendation_engine import service

        return getattr(service, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
