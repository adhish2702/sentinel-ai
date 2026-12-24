"""Both remote providers against stubs: request format, tool calls, errors and the choice of provider."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import anthropic
import httpx
import pytest

from nlp_engine import providers
from nlp_engine.providers import (
    AnthropicProvider,
    OpenAICompatibleProvider,
    ProviderError,
    ToolOutput,
    ToolSpec,
    ToolsUnsupported,
    get_provider,
    report_failure,
)
from shared.config import Settings

TOOL = ToolSpec("team_form", "Recent form", {"type": "object", "properties": {"team": {"type": "string"}}})
ASK = [{"role": "user", "content": "How are Arsenal doing?"}]


# ---------------------------------------------------------------------------------- Anthropic ----
class FakeClient:
    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def claude(reason, *blocks):
    return NS(stop_reason=reason, content=list(blocks), usage=NS(output_tokens=7))


def http_error(kind, status):
    request = httpx.Request("POST", "https://example.invalid")
    return kind("no", response=httpx.Response(status, request=request), body=None)


def test_anthropic_tool_round_trip():
    thinking = NS(type="thinking", thinking="", signature="x")
    call = NS(type="tool_use", id="t1", name="team_form", input={"team": "Arsenal"})
    client = FakeClient(claude("tool_use", thinking, call), claude("end_turn", NS(type="text", text="Well [S1].")))
    conversation = AnthropicProvider("claude-test", client=client).start("rules", ASK, [TOOL])
    step = conversation.step()
    assert [(c.id, c.name, c.arguments, c.invalid) for c in step.tool_calls] == [("t1", "team_form", {"team": "Arsenal"}, None)]
    conversation.add_tool_outputs([ToolOutput("t1", "{}", False)])
    final = conversation.step(allow_tools=False)
    assert (final.text, final.tool_calls, final.output_tokens) == ("Well [S1].", [], 7)
    first, second = client.requests
    assert first["model"] == "claude-test"
    assert first["system"] == "rules"
    assert first["tools"][0]["name"] == "team_form"
    assert second["tool_choice"] == {"type": "none"}
    # earlier turns go back unchanged, thinking included, followed by the tool result
    assert second["messages"][1] == {"role": "assistant", "content": [thinking, call]}
    assert second["messages"][2]["content"][0]["tool_use_id"] == "t1"


@pytest.mark.parametrize(("response", "message"), [
    (http_error(anthropic.AuthenticationError, 401), "rejected the API key"),
    (http_error(anthropic.RateLimitError, 429), "rate limit"),
    (http_error(anthropic.InternalServerError, 500), "HTTP 500"),
    (anthropic.APIConnectionError(request=httpx.Request("POST", "https://example.invalid")), "could not be reached"),
    (claude("refusal"), "declined"),
    (claude("something_new"), "stopped early"),
])
def test_anthropic_failures_become_provider_errors(response, message):
    conversation = AnthropicProvider("claude-test", client=FakeClient(response)).start("rules", ASK, [])
    with pytest.raises(ProviderError, match=message):
        conversation.step()


def test_a_truncated_turn_runs_no_tools():
    call = NS(type="tool_use", id="t1", name="team_form", input={})
    step = AnthropicProvider("m", client=FakeClient(claude("max_tokens", call))).start("rules", ASK, [TOOL]).step()
    assert step.truncated
    assert step.tool_calls == []


# -------------------------------------------------------------------------- OpenAI compatible ----
def server(*replies):
    """Provider on a fake server, the requests it received and the pauses between attempts."""
    requests, pauses, queue = [], [], list(replies)

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    provider = OpenAICompatibleProvider("http://llm.test/v1/", "local", "k", httpx.MockTransport(handle), pauses.append)
    return provider, requests, pauses


def completion(content="", calls=None, finish="stop"):
    message = {"role": "assistant", "content": content} | ({"tool_calls": calls} if calls else {})
    return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": finish}],
                                     "usage": {"completion_tokens": 5}})


def test_openai_tool_round_trip():
    calls = [{"id": "c1", "type": "function", "function": {"name": "team_form", "arguments": '{"team": "Arsenal"}'}},
             {"id": "c2", "type": "function", "function": {"name": "team_form", "arguments": "{broken"}}]
    provider, requests, _ = server(completion(calls=calls), completion("Fine [S1]."))
    conversation = provider.start("rules", ASK, [TOOL])
    step = conversation.step()
    assert step.tool_calls[0].arguments == {"team": "Arsenal"}
    assert step.tool_calls[1].invalid
    conversation.add_tool_outputs([ToolOutput("c1", "{}"), ToolOutput("c2", "bad", True)])
    assert conversation.step(allow_tools=False).text == "Fine [S1]."
    first, second = (json.loads(r.content) for r in requests)
    assert str(requests[0].url) == "http://llm.test/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer k"
    assert first["messages"][0] == {"role": "system", "content": "rules"}
    assert "tools" in first
    assert "tools" not in second
    assert [m["role"] for m in second["messages"]] == ["system", "user", "assistant", "tool", "tool"]
    assert second["messages"][-1]["content"].startswith("ERROR")


def test_transient_errors_are_retried():
    provider, requests, pauses = server(httpx.Response(503), httpx.Response(429, headers={"retry-after": "2"}), completion("ok"))
    assert provider.start("rules", ASK, []).step().text == "ok"
    assert len(requests) == 3
    assert pauses == [0.5, 2.0]


@pytest.mark.parametrize(("replies", "message", "attempts"), [
    ([httpx.Response(500)] * 3, "HTTP 500", 3), ([httpx.ConnectError("no")] * 3, "could not be reached", 3),
    ([httpx.ReadTimeout("slow")], "did not answer", 1), ([httpx.Response(401)], "rejected the API key", 1),
    ([httpx.Response(200, text="<html>")], "unreadable", 1), ([httpx.Response(200, json={"choices": []})], "unreadable", 1),
])
def test_openai_failures_become_provider_errors(replies, message, attempts):
    provider, requests, _ = server(*replies)
    with pytest.raises(ProviderError, match=message):
        provider.start("rules", ASK, []).step()
    assert len(requests) == attempts


def test_a_model_without_tools_is_recognised():
    provider, _, _ = server(httpx.Response(400, json={"error": "local does not support tools"}))
    with pytest.raises(ToolsUnsupported):
        provider.start("rules", ASK, [TOOL]).step()


# ------------------------------------------------------------------------------------- choice ----
def settings(**values) -> Settings:
    empty = {"llm_provider": "auto", "anthropic_api_key": "", "openai_base_url": "", "openai_model": "", "openai_api_key": ""}
    return Settings(**(empty | values))


@pytest.mark.parametrize(("values", "name"), [
    ({}, "grounded_fallback"), ({"anthropic_api_key": "test-value"}, "anthropic"),
    ({"openai_base_url": "http://llm.test/v1", "openai_model": "local"}, "openai_compatible"),
    ({"openai_base_url": "http://llm.test/v1"}, "grounded_fallback"),
    ({"llm_provider": "grounded_fallback", "anthropic_api_key": "test-value"}, "grounded_fallback"),
    ({"llm_provider": "nonsense"}, "grounded_fallback"), ({"llm_provider": "openai_compatible"}, "grounded_fallback"),
])
def test_choice_of_provider(values, name):
    provider = get_provider(settings(**values))
    assert provider.name == name
    assert provider.is_fallback == (name == "grounded_fallback")
    assert provider.message


def test_an_unset_key_in_the_environment_is_not_used_by_auto(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "belongs-to-another-program")
    assert get_provider(settings()).is_fallback


def test_a_failed_provider_rests_and_returns(monkeypatch):
    configured = settings(anthropic_api_key="test-value")
    report_failure(get_provider(configured), "The rate limit was reached.")
    resting = get_provider(configured)
    assert resting.is_fallback
    assert resting.failure == "The rate limit was reached."
    assert "rate limit" in resting.message
    clock = providers.time.monotonic() + providers.REST_SECONDS + 1
    monkeypatch.setattr(providers.time, "monotonic", lambda: clock)
    assert get_provider(configured).name == "anthropic"
