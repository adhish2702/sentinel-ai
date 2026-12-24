"""Claude through the official Anthropic SDK (Messages API with tool use)."""

from __future__ import annotations

from typing import Any

from nlp_engine.providers.base import ProviderError, Step, ToolCall, ToolOutput, ToolSpec

REQUEST_TIMEOUT_SECONDS = 90.0
MAX_RETRIES = 2  # handled by the SDK, with backoff and Retry-After
MAX_OUTPUT_TOKENS = 16_000  # thinking counts towards this limit
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"
    is_fallback = False

    def __init__(self, model: str, api_key: str = "", client: Any = None) -> None:
        self.model = model
        self.message = f"Answers are written by {model} from database queries and retrieved passages."
        self._api_key = api_key
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            import anthropic

            # Without an explicit key the SDK looks for its own credentials (environment or `ant auth login`).
            credentials = {"api_key": self._api_key} if self._api_key else {}
            try:
                self._client = anthropic.Anthropic(
                    timeout=REQUEST_TIMEOUT_SECONDS, max_retries=MAX_RETRIES, **credentials
                )
            except (anthropic.AnthropicError, ValueError) as exc:
                raise ProviderError("The Anthropic client could not be created: no usable credentials.") from exc
        return self._client

    def start(self, system: str, messages: list[dict[str, str]], tools: list[ToolSpec]) -> AnthropicConversation:
        return AnthropicConversation(self, system, messages, tools)


class AnthropicConversation:
    def __init__(self, provider: AnthropicProvider, system: str, messages: list[dict[str, str]],
                 tools: list[ToolSpec]) -> None:
        self._provider = provider
        self._system = system
        self._messages: list[dict[str, Any]] = [dict(m) for m in messages]
        self._tools = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
        ]

    def step(self, *, allow_tools: bool = True) -> Step:
        request: dict[str, Any] = {
            "model": self._provider.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": self._system,
            "messages": self._messages,
            # Tools and system never change within a conversation, so the whole prefix is cacheable.
            "cache_control": {"type": "ephemeral"},
            "output_config": {"effort": "medium"},
            # A safety classifier can decline a harmless question; the API then retries on another model.
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if self._tools:
            request["tools"] = self._tools
            request["tool_choice"] = {"type": "auto" if allow_tools else "none"}
        response = self._create(request)
        # Sent back unchanged, thinking blocks included: the API rejects edited history.
        self._messages.append({"role": "assistant", "content": response.content})
        return self._read(response)

    def add_tool_outputs(self, outputs: list[ToolOutput]) -> None:
        self._messages.append({
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": o.call_id, "content": o.content, "is_error": o.is_error}
                for o in outputs
            ],
        })

    def add_user(self, text: str) -> None:
        self._messages.append({"role": "user", "content": text})

    def _create(self, request: dict[str, Any]) -> Any:
        import anthropic

        client = self._provider.client
        model = self._provider.model
        try:
            return client.beta.messages.create(**request)
        except anthropic.AuthenticationError as exc:
            raise ProviderError("Anthropic rejected the API key.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError(f"The Anthropic account has no access to {model}.") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderError(f"Anthropic does not offer the model {model} to this account.") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("The Anthropic rate limit was reached.") from exc
        except anthropic.APITimeoutError as exc:
            raise ProviderError(f"Anthropic did not answer within {REQUEST_TIMEOUT_SECONDS:.0f} seconds.") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Anthropic returned an error (HTTP {exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Anthropic could not be reached.") from exc
        except (anthropic.AnthropicError, TypeError) as exc:  # e.g. no credentials at request time
            raise ProviderError("The Anthropic request could not be made. Check the credentials.") from exc

    @staticmethod
    def _read(response: Any) -> Step:
        reason = response.stop_reason
        if reason == "refusal":
            raise ProviderError("The language model declined to answer this question.")
        if reason not in ("end_turn", "tool_use", "max_tokens", "stop_sequence"):
            raise ProviderError(f"The language model stopped early ({reason}).")
        text = "\n\n".join(b.text for b in response.content if b.type == "text" and b.text.strip())
        # Tool calls in a truncated turn can be incomplete, so they only count when the model asked for them.
        calls = [
            ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else {},
                     None if isinstance(b.input, dict) else "arguments must be a JSON object")
            for b in response.content if b.type == "tool_use"
        ] if reason == "tool_use" else []
        return Step(text=text, tool_calls=calls, truncated=reason == "max_tokens",
                    output_tokens=getattr(response.usage, "output_tokens", 0) or 0)
