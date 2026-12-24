"""The small football world of the integration tests, without a network, a language model or an embedding model."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from nlp_engine import providers
from nlp_engine.providers import ProviderError, Step
from nlp_engine.tools import store


@pytest.fixture(autouse=True)
def _fresh_state(monkeypatch):
    """No cached tables or provider failures from another test, and no accidental model download."""
    def blocked(*_args, **_kwargs):
        raise AssertionError("this test tried to load a language or embedding model")

    monkeypatch.setattr("nlp_engine.embeddings._load", blocked)
    store.clear_cache()
    providers.report_success()
    yield
    store.clear_cache()
    providers.report_success()


@pytest.fixture
def world(database, isolated_storage):
    """Seeded test database and an empty model and index folder."""


class ScriptedModel:
    """A provider that plays back prepared turns. A turn is a Step, an exception, or a function of the conversation."""

    name, model, is_fallback, message = "scripted", "scripted-1", False, "test"

    def __init__(self, *turns: Step | Exception | Callable[[ScriptedModel], Step]) -> None:
        self.turns = list(turns)
        self.system = ""
        self.messages: list[dict[str, str]] = []
        self.tools: list = []
        self.outputs: list = []
        self.corrections: list[str] = []
        self.tools_allowed: list[bool] = []

    def start(self, system, messages, tools):
        self.system, self.messages, self.tools = system, messages, tools
        return self

    def step(self, *, allow_tools=True):
        self.tools_allowed.append(allow_tools)
        if not self.turns:
            raise ProviderError("The script is over.")
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return turn(self) if callable(turn) else turn

    def add_tool_outputs(self, outputs):
        self.outputs += outputs

    def add_user(self, text):
        self.corrections.append(text)


@pytest.fixture
def scripted() -> type[ScriptedModel]:
    return ScriptedModel
