"""Stand-ins for the engines. They exist in tests only; the product never falls back to them."""

from __future__ import annotations

import sys
from collections.abc import Callable
from types import ModuleType

import pytest

from shared.registry import ModelNotTrained


@pytest.fixture
def fake_engine(monkeypatch) -> Callable[..., ModuleType]:
    """``fake_engine("ml_engine.prediction.match", predict_match=...)`` replaces the whole module.

    Going through ``sys.modules`` keeps heavy libraries out of these tests.
    """
    def install(name: str, **attributes) -> ModuleType:
        module = ModuleType(name)
        for key, value in attributes.items():
            setattr(module, key, value)
        monkeypatch.setitem(sys.modules, name, module)
        return module

    return install


@pytest.fixture(autouse=True)
def _no_trained_xg(fake_engine) -> None:
    def model_xg(_shots):
        raise ModelNotTrained("Model 'xg' has no active version")

    fake_engine("ml_engine.prediction.xg", model_xg=model_xg)
