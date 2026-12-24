"""The football analyst: ``answer(question, history)``.

With a language model, the model chooses among read-only tools and writes the text; its figures and
citations are then checked against what the tools returned. Without one, or when it fails, the same
tools are chosen by rules and the text is composed from fixed patterns. A failure is always visible
in the answer, never silent.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from nlp_engine.chatbot.grounded import Reply, respond
from nlp_engine.chatbot.reports import unavailable
from nlp_engine.chatbot.understand import MAX_QUESTION, Request, interpret
from nlp_engine.providers import (
    Conversation,
    Provider,
    ProviderError,
    ToolCall,
    ToolOutput,
    ToolsUnsupported,
    get_provider,
    report_failure,
    report_success,
)
from nlp_engine.rag.grounding import CITATION, SourceBook, cited, figures, unsupported_figures
from nlp_engine.rag.prompts import ANALYST, ANALYST_WITHOUT_TOOLS
from nlp_engine.tools import TOOLS, run_tool, store
from nlp_engine.tools.base import ToolResult
from nlp_engine.tools.players import coverage_note
from nlp_engine.tools.teams import as_of

log = logging.getLogger("sentinel.nlp.analyst")

MAX_STEPS = 6  # model turns with tools
MAX_CALLS_PER_STEP = 6
MAX_TOTAL_TOKENS = 12_000  # written by the model for one question
MAX_SECONDS = 120.0
HISTORY_MESSAGES, HISTORY_CHARACTERS = 8, 2_000


def answer(question: str, history: list[dict[str, str]] | None = None, *, provider: Provider | None = None) -> dict[str, Any]:
    """``content, sources, provider, is_fallback, suggestions`` as in ``api.ChatMessageOut``."""
    history = history or []
    provider = provider or get_provider()
    request = interpret(question, history)
    if provider.is_fallback:
        return _composed(request, getattr(provider, "failure", None))
    try:
        result = _with_model(provider, request, question[:MAX_QUESTION], history)
    except ProviderError as exc:
        return _failed(provider, request, str(exc))
    except Exception:  # whatever a vendor's client raises, the question can still be answered from the data
        log.exception("Unexpected failure while %s wrote an answer", provider.name)
        return _failed(provider, request, "It failed unexpectedly.")
    report_success()
    return result


def _failed(provider: Provider, request: Request, reason: str) -> dict[str, Any]:
    report_failure(provider, reason)
    return _composed(request, reason)


def _composed(request: Request, failure: str | None) -> dict[str, Any]:
    reply = respond(request)
    content = f"{reply.content}\n\n_{unavailable(failure)}_" if failure else reply.content
    return {"content": content, "sources": reply.book.refs(cited(content)), "provider": "grounded_fallback", "is_fallback": True,
            "suggestions": reply.suggestions}


# ----------------------------------------------------------------------- with a language model ---
def _with_model(provider: Provider, request: Request, question: str, history: list[dict[str, str]]) -> dict[str, Any]:
    messages = [*_past(history), {"role": "user", "content": question}]
    book = SourceBook()
    try:
        conversation = provider.start(ANALYST, messages, [tool.spec() for tool in TOOLS.values()])
        text, truncated = _tool_loop(conversation, book)
    except ToolsUnsupported:
        book, conversation = _with_evidence(provider, request, messages)
        step = conversation.step(allow_tools=False)
        text, truncated = step.text, step.truncated
    if not text:
        raise ProviderError("The language model returned an empty answer.")
    text, truncated = _checked(conversation, text, truncated, book, _given(question))
    if truncated:
        text += "\n\n_The answer was cut off at the length limit._"
    used = cited(text)
    return {"content": text, "sources": book.refs(used or None), "provider": provider.name, "is_fallback": False,
            "suggestions": _suggestions(request)}


def _past(history: list[dict[str, str]]) -> list[dict[str, str]]:
    """Recent turns, starting with a question and alternating. Old citation markers would point to other sources now."""
    out: list[dict[str, str]] = []
    for message in history[-HISTORY_MESSAGES:]:
        role = "user" if message.get("role") == "user" else "assistant"
        text = CITATION.sub("", message.get("content") or "").strip()[:HISTORY_CHARACTERS]
        if not text or (not out and role == "assistant"):
            continue
        if out and out[-1]["role"] == role:
            out[-1] = {"role": role, "content": f"{out[-1]['content']}\n\n{text}"}
        else:
            out.append({"role": role, "content": text})
    return out if not out or out[-1]["role"] == "assistant" else out[:-1]


def _tool_loop(conversation: Conversation, book: SourceBook) -> tuple[str, bool]:
    """Let the model query until it answers. Steps, calls, tokens and time are bounded; the last turn has no tools."""
    started, tokens = time.monotonic(), 0
    for number in range(1, MAX_STEPS + 1):
        more = number < MAX_STEPS and tokens < MAX_TOTAL_TOKENS and time.monotonic() - started < MAX_SECONDS
        step = conversation.step(allow_tools=more)
        tokens += step.output_tokens
        if not step.tool_calls or not more:
            return step.text, step.truncated
        conversation.add_tool_outputs([
            _run(call, book) if i < MAX_CALLS_PER_STEP else ToolOutput(call.id, "Too many calls at once. Ask again if needed.", True)
            for i, call in enumerate(step.tool_calls)])
    raise ProviderError("The language model did not finish its answer.")


def _run(call: ToolCall, book: SourceBook) -> ToolOutput:
    if call.invalid:
        return ToolOutput(call.id, call.invalid, True)
    results = run_tool(call.name, call.arguments)
    return ToolOutput(call.id, "\n".join(book.for_model(r) for r in results), not any(r.ok for r in results))


def _with_evidence(provider: Provider, request: Request, messages: list[dict[str, str]]) -> tuple[SourceBook, Conversation]:
    """For models without tool calling: the rules choose the queries, the model only writes."""
    gathered = respond(request)
    book = gathered.book
    evidence = "\n".join(book.for_model(r) for r in list(book.results)) or gathered.content
    last = {"role": "user", "content": f"{messages[-1]['content']}\n\n<evidence>\n{evidence}\n</evidence>"}
    return book, provider.start(ANALYST_WITHOUT_TOOLS, [*messages[:-1], last], [])


# ---------------------------------------------------------------------------------- checking -----
_YEAR = re.compile(r"\b(?:19|20)\d{2}(?:\s*[/–-]\s*\d{2,4})?\b")


def _given(question: str) -> ToolResult:
    """Figures that need no source: what the data covers, and years the user asked about ("nothing about 2023/24").

    Other numbers from the question are left out, so that a false claim in it cannot pass as verified."""
    return ToolResult("Coverage", f"{coverage_note()} {as_of()}", notes=[store.seasons()[-1], *_YEAR.findall(question)])


def _problems(text: str, book: SourceBook, given: ToolResult) -> list[str]:
    known = {f"S{i}" for i in range(1, len(book.results) + 1)}
    out = []
    if invented := [m for m in cited(text) if m not in known]:
        out.append(f"these citations do not exist: {', '.join(invented)}")
    if missing := unsupported_figures(text, [*book.results, given]):
        out.append(f"these figures are in no source: {', '.join(missing)}")
    if book.results and figures(text) and not cited(text):
        out.append("figures are given without a citation")
    return out


def _checked(conversation: Conversation, text: str, truncated: bool, book: SourceBook, given: ToolResult) -> tuple[str, bool]:
    """One chance to correct unsupported statements; what remains is flagged in the answer."""
    problems = _problems(text, book, given)
    if problems:
        log.info("Answer failed the source check: %s", "; ".join(problems))
        conversation.add_user(
            f"An automatic check found that {'; '.join(problems)}. Write the whole answer again using only figures from the sources "
            "above, each with its marker. Leave out what no source supports. Do not mention this check.")
        try:
            step = conversation.step(allow_tools=False)
        except ProviderError as exc:  # the first answer is still useful, with the warning below
            log.warning("No corrected answer: %s", exc)
        else:
            if step.text and len(remaining := _problems(step.text, book, given)) <= len(problems):
                text, truncated, problems = step.text, step.truncated, remaining
    known = {f"S{i}" for i in range(1, len(book.results) + 1)}
    if any(m not in known for m in cited(text)):
        text = CITATION.sub(lambda m: _keep(m, known), text)
    if missing := unsupported_figures(text, [*book.results, given]):
        text += (f"\n\n**Not verified:** {', '.join(missing)}. No source behind this answer contains "
                 f"{'this figure' if len(missing) == 1 else 'these figures'}, so do not rely on {'it' if len(missing) == 1 else 'them'}.")
    elif problems:
        text += "\n\n**Not verified:** parts of this answer do not name their source."
    return text, truncated


def _keep(match: re.Match[str], known: set[str]) -> str:
    kept = [m for m in re.findall(r"S\d+", match[1]) if m in known]
    return f"[{', '.join(kept)}]" if kept else ""


def _suggestions(request: Request) -> list[str]:
    """The same tested follow-ups as without a model. They are optional, so a failure here must not cost the answer."""
    from sqlalchemy.exc import SQLAlchemyError

    if request.intent == "unknown":  # would only run a document search for generic suggestions
        from nlp_engine.chatbot.grounded import START

        return list(START)
    try:
        reply: Reply = respond(request)
    except (SQLAlchemyError, LookupError, ValueError):
        log.exception("No suggestions for intent %s", request.intent)
        return []
    return reply.suggestions


__all__ = ["answer"]
