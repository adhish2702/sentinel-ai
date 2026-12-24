"""The contract every language-model provider fulfils.

A provider opens a ``Conversation`` that keeps its messages in the vendor's native format. That
matters for tool use: Anthropic requires earlier assistant turns to be sent back unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(RuntimeError):
    """The remote model could not produce a usable answer. The message is safe to show to users."""


class ToolsUnsupported(ProviderError):
    """The model behind the server cannot call tools; the caller should send evidence as text."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    # set when the model produced arguments that are not a JSON object; the call must not run
    invalid: str | None = None


@dataclass(frozen=True)
class ToolOutput:
    call_id: str
    content: str
    is_error: bool = False


@dataclass
class Step:
    """One model turn."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    truncated: bool = False
    output_tokens: int = 0


class Conversation(Protocol):
    def step(self, *, allow_tools: bool = True) -> Step:
        """Ask for the next turn. ``allow_tools=False`` asks for a final written answer."""

    def add_tool_outputs(self, outputs: list[ToolOutput]) -> None: ...

    def add_user(self, text: str) -> None: ...


class Provider(Protocol):
    name: str
    model: str | None
    is_fallback: bool
    message: str

    def start(self, system: str, messages: list[dict[str, str]], tools: list[ToolSpec]) -> Conversation: ...
