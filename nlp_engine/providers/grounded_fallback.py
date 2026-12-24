"""No language model: the analyst composes answers from query results and retrieved passages."""

from __future__ import annotations

from nlp_engine.providers.base import Conversation, ProviderError, ToolSpec

NOT_CONFIGURED = (
    "No language model is configured. Answers are composed directly from database queries and indexed documents, "
    "so every figure is exact but phrasing is fixed and only supported question types are answered. "
    "Set SENTINEL_ANTHROPIC_API_KEY or SENTINEL_OPENAI_BASE_URL to enable a language model."
)


class GroundedFallbackProvider:
    name = "grounded_fallback"
    model: str | None = None
    is_fallback = True

    def __init__(self, message: str = NOT_CONFIGURED, failure: str | None = None) -> None:
        self.message = message
        self.failure = failure  # why a configured model is not used right now; shown with every answer

    def start(self, system: str, messages: list[dict[str, str]], tools: list[ToolSpec]) -> Conversation:
        raise ProviderError("The grounded fallback has no language model to talk to.")
