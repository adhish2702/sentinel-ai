"""Shared types of the structured-query tools."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from nlp_engine.providers.base import ToolSpec

Status = Literal["ok", "ambiguous", "not_found", "unavailable"]


@dataclass
class ToolResult:
    """What a query returned: a small table for people, plus ``facts`` for code that writes prose."""

    title: str
    detail: str  # what was queried, in words
    rows: list[dict[str, Any]] = field(default_factory=list)
    link: str | None = None  # in-app route
    notes: list[str] = field(default_factory=list)  # caveats the answer must carry
    facts: dict[str, Any] = field(default_factory=dict)
    status: Status = "ok"
    options: list[str] = field(default_factory=list)  # what the user may have meant
    kind: Literal["query", "document"] = "query"
    score: float | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def failure(status: Status, title: str, detail: str, options: list[str] | None = None) -> ToolResult:
    return ToolResult(title=title, detail=detail, status=status, options=options or [])


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    arguments: type[BaseModel]
    run: Callable[..., ToolResult | list[ToolResult]]

    def spec(self) -> ToolSpec:
        schema = self.arguments.model_json_schema()
        return ToolSpec(self.name, self.description, {
            "type": "object",
            "properties": {k: _plain(v) for k, v in schema.get("properties", {}).items()},
            "required": schema.get("required", []),
            "additionalProperties": False,
        })


def _plain(prop: dict[str, Any]) -> dict[str, Any]:
    """Drop pydantic's titles and unwrap ``X | None`` so that small local models can read the schema."""
    options = [o for o in prop.get("anyOf", []) if o.get("type") != "null"]
    merged = {**prop, **options[0]} if len(options) == 1 else dict(prop)
    return {k: v for k, v in merged.items() if k not in ("title", "anyOf", "default")}
