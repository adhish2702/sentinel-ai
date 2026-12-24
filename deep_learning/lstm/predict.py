"""Serve the active form sequence model."""

from __future__ import annotations

import threading
import time

import numpy as np
import pandas as pd
import torch
from sqlalchemy import text

from deep_learning.common import load_artifact
from deep_learning.lstm.dataset import COLUMNS, FormHistory, Scaler, build_history
from deep_learning.lstm.model import FormSequenceModel
from shared.db.session import get_engine
from shared.registry import load_active

NAME = "form_sequence"
_CHECK_EVERY_SECONDS = 60.0
_lock = threading.Lock()
_history: FormHistory | None = None
_signature: tuple | None = None
_season = ""
_checked_at = 0.0


class LoadedFormModel:
    def __init__(self, payload: dict) -> None:
        config = payload["config"]
        self.length, self.leagues = config["sequence_length"], payload["leagues"]
        self.scaler = Scaler.from_dict(payload["scaler"])
        self.models = []
        for state in payload["state_dicts"]:
            model = FormSequenceModel(config["cell"], len(self.leagues), config["hidden"], config["head"], config["dropout"])
            model.load_state_dict(state)
            self.models.append(model.eval())

    def probabilities(self, home: np.ndarray, away: np.ndarray, context: np.ndarray, competition_id: int) -> np.ndarray:
        league = self.leagues.index(competition_id) if competition_id in self.leagues else len(self.leagues)
        inputs = (torch.from_numpy(self.scaler.steps(home[None, -self.length:])),
                  torch.from_numpy(self.scaler.steps(away[None, -self.length:])),
                  torch.from_numpy(self.scaler.context(context[None])), torch.tensor([league]))
        with torch.inference_mode():
            return np.mean([torch.softmax(m(*inputs).double(), dim=1)[0].numpy() for m in self.models], axis=0)


def load(path) -> LoadedFormModel:
    return LoadedFormModel(load_artifact(path))


def current_history() -> tuple[FormHistory, str]:
    """History from the database, rebuilt when results have been added. Also returns the latest season."""
    global _history, _signature, _season, _checked_at
    with _lock:
        now = time.monotonic()
        if _history is not None and now - _checked_at < _CHECK_EVERY_SECONDS:
            return _history, _season
        with get_engine().connect() as connection:
            signature = tuple(connection.execute(
                text("select count(*), max(id), max(date), sum(home_goals * 7 + away_goals) from matches")).one())
            if _history is None or signature != _signature:
                columns = ", ".join(COLUMNS)
                frame = pd.read_sql(text(f"select {columns} from matches order by date, id"), connection)  # noqa: S608
                if frame.empty:
                    raise LookupError("There are no matches in the database.")
                _history, _season, _signature = build_history(frame), str(frame["season"].max()), signature
        _checked_at = now
        return _history, _season


def refresh() -> None:
    """Forget cached results, e.g. after an ingestion."""
    global _history
    with _lock:
        _history = None


def sequence_probabilities(home_id: int, away_id: int) -> dict[str, float]:
    """``{home, draw, away}`` for the next meeting of two teams, from matches in the database."""
    if home_id == away_id:
        raise ValueError("A team cannot play itself.")
    _, model = load_active(NAME, load)
    history, season = current_history()
    for team in (home_id, away_id):
        if team not in history.teams:
            raise LookupError(f"No matches for team {team}.")
    competition = history.league_of[home_id]
    p = model.probabilities(*history.describe(home_id, away_id, competition, season, None), competition)
    return {"home": float(p[0]), "draw": float(p[1]), "away": float(p[2])}
