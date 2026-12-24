"""Any server that speaks the OpenAI chat-completions protocol: Ollama, vLLM, LM Studio and others."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

from nlp_engine.providers.base import ProviderError, Step, ToolCall, ToolOutput, ToolSpec, ToolsUnsupported

log = logging.getLogger("sentinel.nlp.providers")

# Local models can need a while for the first token, but a dead server should fail fast.
TIMEOUT = httpx.Timeout(120.0, connect=5.0)
MAX_ATTEMPTS = 3
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}
MAX_OUTPUT_TOKENS = 4_096


class OpenAICompatibleProvider:
    name = "openai_compatible"
    is_fallback = False

    def __init__(self, base_url: str, model: str, api_key: str = "", transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.model = model
        self.message = f"Answers are written by {model} from database queries and retrieved passages."
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._transport = transport
        self._sleep = sleep

    def start(self, system: str, messages: list[dict[str, str]], tools: list[ToolSpec]) -> OpenAIConversation:
        return OpenAIConversation(self, system, messages, tools)

    def post(self, payload: dict[str, Any]) -> dict[str, Any]:
        """One chat completion with bounded retries on transient failures."""
        reason = ""
        with httpx.Client(timeout=TIMEOUT, headers=self._headers, transport=self._transport) as client:
            for attempt in range(1, MAX_ATTEMPTS + 1):
                retry_after = None
                try:
                    response = client.post(f"{self._base_url}/chat/completions", json=payload)
                except httpx.TimeoutException:
                    # Generation already took the full budget once; trying again would only double the wait.
                    raise ProviderError(f"The language model server did not answer within {TIMEOUT.read:.0f} seconds.") from None
                except httpx.HTTPError as exc:
                    reason = "The language model server could not be reached."
                    log.warning("LLM request failed (%s), attempt %d", type(exc).__name__, attempt)
                else:
                    if response.is_success:
                        return self._json(response)
                    self._raise_if_permanent(response, payload)
                    reason = f"The language model server returned HTTP {response.status_code}."
                    retry_after = response.headers.get("retry-after")
                if attempt < MAX_ATTEMPTS:
                    self._sleep(_delay(attempt, retry_after))
        raise ProviderError(reason)

    def _raise_if_permanent(self, response: httpx.Response, payload: dict[str, Any]) -> None:
        if response.status_code in RETRY_STATUS:
            return
        body = response.text.lower()
        # Ollama: "does not support tools"; vLLM: '"auto" tool choice requires --enable-auto-tool-choice'.
        if "tools" in payload and response.status_code in (400, 404, 422, 501) and "tool" in body:
            raise ToolsUnsupported(f"{self.model} does not support tool calling on this server.")
        if response.status_code in (401, 403):
            raise ProviderError("The language model server rejected the API key.")
        if response.status_code == 404:
            raise ProviderError(f"The language model server does not offer the model {self.model}.")
        raise ProviderError(f"The language model server rejected the request (HTTP {response.status_code}).")

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
            data["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("The language model server returned an unreadable response.") from exc
        return data


def _delay(attempt: int, retry_after: str | None) -> float:
    try:
        return min(float(retry_after), 10.0) if retry_after else 0.5 * 2 ** (attempt - 1)
    except ValueError:  # an HTTP date instead of seconds
        return 1.0


class OpenAIConversation:
    def __init__(self, provider: OpenAICompatibleProvider, system: str, messages: list[dict[str, str]],
                 tools: list[ToolSpec]) -> None:
        self._provider = provider
        self._messages: list[dict[str, Any]] = [{"role": "system", "content": system}, *map(dict, messages)]
        self._tools = [
            {"type": "function",
             "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
            for t in tools
        ]

    def step(self, *, allow_tools: bool = True) -> Step:
        payload: dict[str, Any] = {
            "model": self._provider.model, "messages": self._messages, "max_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.2, "stream": False,
        }
        if self._tools and allow_tools:
            payload["tools"] = self._tools
        data = self._provider.post(payload)
        choice = data["choices"][0]
        message = choice["message"]
        raw_calls = message.get("tool_calls") or []
        kept = {"role": "assistant", "content": message.get("content") or ""}
        if raw_calls:
            kept["tool_calls"] = raw_calls
        self._messages.append(kept)
        return Step(
            text=(message.get("content") or "").strip(),
            tool_calls=[_tool_call(call, i) for i, call in enumerate(raw_calls)],
            truncated=choice.get("finish_reason") == "length",
            output_tokens=(data.get("usage") or {}).get("completion_tokens") or 0,
        )

    def add_tool_outputs(self, outputs: list[ToolOutput]) -> None:
        self._messages.extend(
            {"role": "tool", "tool_call_id": o.call_id, "content": f"ERROR: {o.content}" if o.is_error else o.content}
            for o in outputs
        )

    def add_user(self, text: str) -> None:
        self._messages.append({"role": "user", "content": text})


def _tool_call(raw: dict[str, Any], index: int) -> ToolCall:
    function = raw.get("function") or {}
    arguments, invalid = function.get("arguments"), None
    if isinstance(arguments, str):  # the protocol says string, some servers send an object
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            arguments, invalid = {}, "arguments are not valid JSON"
    if not isinstance(arguments, dict):
        arguments, invalid = {}, "arguments must be a JSON object"
    return ToolCall(raw.get("id") or f"call_{index}", function.get("name") or "", arguments, invalid)
