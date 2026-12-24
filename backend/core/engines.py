"""Lazy access to engine modules, with errors that tell the operator what is missing."""

from __future__ import annotations

import importlib
import logging
import threading
from collections.abc import Callable
from typing import Any

from backend.core.errors import Unavailable
from shared.registry import ModelNotTrained

log = logging.getLogger("sentinel.api")
# Used by the most visited pages. scikit-learn and the boosting libraries take seconds to import.
WARM_MODULES = ("ml_engine.prediction.match", "ml_engine.prediction.xg", "recommendation_engine.service", "mlflow")
WARM_CALLS = (("ml_engine.prediction.match", "warm_up"),)


def engine(module: str, attribute: str) -> Callable[..., Any]:
    """Import ``attribute`` on first use so that the API starts without torch and friends."""
    try:
        loaded = importlib.import_module(module)
    except ModuleNotFoundError as exc:
        raise Unavailable(f"The component '{module}' is not installed on this server ({exc.name})") from exc
    return getattr(loaded, attribute)


def warm_up() -> threading.Thread:
    def load() -> None:
        for module in WARM_MODULES:
            try:
                importlib.import_module(module)
            except Exception:  # the request that needs it will report the problem to its user
                log.warning("engine could not be preloaded", extra={"module_name": module}, exc_info=True)
        for module, function in WARM_CALLS:
            try:
                engine(module, function)()
            except ModelNotTrained as exc:
                log.info("nothing to warm up yet", extra={"module_name": module, "reason": str(exc)})
            except Exception:
                log.warning("engine could not be warmed up", extra={"module_name": module}, exc_info=True)

    thread = threading.Thread(target=load, name="engine-warm-up", daemon=True)
    thread.start()
    return thread
