"""Language-model providers.

``get_provider()`` never raises. A remote provider that failed recently is rested for a short time,
so that one outage does not make every question wait for a timeout, and the reason stays visible.
"""

from __future__ import annotations

import logging
import threading
import time

from nlp_engine.providers.anthropic_provider import AnthropicProvider
from nlp_engine.providers.base import (
    Conversation,
    Provider,
    ProviderError,
    Step,
    ToolCall,
    ToolOutput,
    ToolSpec,
    ToolsUnsupported,
)
from nlp_engine.providers.grounded_fallback import NOT_CONFIGURED, GroundedFallbackProvider
from nlp_engine.providers.openai_compatible import OpenAICompatibleProvider
from shared.config import Settings, get_settings

log = logging.getLogger("sentinel.nlp.providers")

REST_SECONDS = 60.0
_failure: tuple[float, str, str] | None = None  # (monotonic time, provider name, reason)
_lock = threading.Lock()


def report_failure(provider: Provider, reason: str) -> None:
    global _failure
    log.warning("LLM provider %s failed: %s", provider.name, reason)
    with _lock:
        _failure = (time.monotonic(), provider.name, reason)


def report_success() -> None:
    global _failure
    with _lock:
        _failure = None


def get_provider(settings: Settings | None = None) -> Provider:
    """The provider to use now. ``auto``: Anthropic, then an OpenAI-compatible server, then no model."""
    configured = _configured(settings or get_settings())
    failure = _failure
    if configured.is_fallback or failure is None or failure[1] != configured.name:
        return configured
    if time.monotonic() - failure[0] > REST_SECONDS:
        return configured
    return GroundedFallbackProvider(
        f"{configured.name} ({configured.model}) is configured but failed: {failure[2]} "
        f"Answers are composed directly from the database until it is retried, within {REST_SECONDS:.0f} seconds.",
        failure=failure[2],
    )


def _configured(settings: Settings) -> Provider:
    choice = settings.llm_provider.strip().lower() or "auto"
    has_openai = bool(settings.openai_base_url and settings.openai_model)
    if choice not in ("auto", "anthropic", "openai_compatible", "grounded_fallback"):
        return GroundedFallbackProvider(
            f"Unknown SENTINEL_LLM_PROVIDER '{choice}'. Use auto, anthropic, openai_compatible or grounded_fallback. "
            + NOT_CONFIGURED
        )
    # Ambient ANTHROPIC_* credentials are used only when "anthropic" is chosen explicitly: `auto` must not start
    # sending questions to a remote service because of a key that was set for another program.
    if choice == "anthropic" or (choice == "auto" and settings.anthropic_api_key):
        return AnthropicProvider(settings.anthropic_model, settings.anthropic_api_key)
    if choice == "openai_compatible" and not has_openai:
        return GroundedFallbackProvider(
            "openai_compatible is selected but SENTINEL_OPENAI_BASE_URL or SENTINEL_OPENAI_MODEL is empty. "
            + NOT_CONFIGURED
        )
    if choice != "grounded_fallback" and has_openai:
        return OpenAICompatibleProvider(settings.openai_base_url, settings.openai_model, settings.openai_api_key)
    if choice == "grounded_fallback":
        return GroundedFallbackProvider(
            "The language model is switched off (SENTINEL_LLM_PROVIDER=grounded_fallback). Answers are composed "
            "directly from database queries and indexed documents."
        )
    return GroundedFallbackProvider()


__all__ = [
    "AnthropicProvider", "Conversation", "GroundedFallbackProvider", "OpenAICompatibleProvider", "Provider",
    "ProviderError", "Step", "ToolCall", "ToolOutput", "ToolSpec", "ToolsUnsupported", "get_provider",
    "report_failure", "report_success",
]
