"""Numbered sources and the check that every figure in an answer is backed by one of them."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from nlp_engine.text import strip_accents
from nlp_engine.tools.base import ToolResult


@dataclass
class SourceBook:
    """Collects the evidence of one answer. The same evidence always gets the same marker."""

    results: list[ToolResult] = field(default_factory=list)

    def add(self, result: ToolResult) -> str:
        """Returns the citation marker, e.g. "S1". Failed queries are not evidence and are refused."""
        if not result.ok:
            raise ValueError("only successful results can be cited")
        for i, known in enumerate(self.results):
            if (known.title, known.detail) == (result.title, result.detail):
                return f"S{i + 1}"
        self.results.append(result)
        return f"S{len(self.results)}"

    def refs(self, used: Iterable[str] | None = None) -> list[dict[str, Any]]:
        """``api.SourceRef`` dictionaries, optionally only those cited."""
        wanted = set(used) if used is not None else None
        return [{
            "id": f"S{i}", "kind": r.kind, "title": r.title, "detail": r.detail, "link": r.link, "score": r.score,
            "data": r.rows or None,
        } for i, r in enumerate(self.results, start=1) if wanted is None or f"S{i}" in wanted]

    def for_model(self, result: ToolResult) -> str:
        """What a language model sees of a result, with the marker to cite."""
        if not result.ok:
            return json.dumps({"status": result.status, "message": result.detail, "options": result.options},
                              ensure_ascii=False)
        body: dict[str, Any] = {"source": self.add(result), "title": result.title, "detail": result.detail}
        if result.rows:
            body["data"] = result.rows
        if result.notes:
            body["caveats"] = result.notes
        return json.dumps(body, ensure_ascii=False, default=str)


CITATION = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]")


def cited(text: str) -> list[str]:
    """Markers in order of first use; "[S1, S2]" counts as two."""
    return list(dict.fromkeys(m for group in CITATION.findall(text) for m in re.findall(r"S\d+", group)))


# ----------------------------------------------------------------------------- numbers -----------
_NUMBER = re.compile(r"(?<![\w.,])[-+−]?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?![\w]|[.,]\d)")
_ORDINAL = re.compile(r"(?<![\w.,])(\d+)(?:st|nd|rd|th)\b")
_LIST_MARKER = re.compile(r"^\s*(?:#+\s*)?\d+[.)]\s", re.MULTILINE)
_SEASON = re.compile(r"\b((?:19|20)\d{2})\s*[/–-]\s*(\d{2}|(?:19|20)\d{2})\b(?!\s*[-–]\s*\d)")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_COMPOUND = re.compile(r"\d+(?:[-–:]\d+)+")  # scores 4-0, formations 4-2-3-1
_NAMES_WITH_NUMBERS = re.compile(r"\bLigue 1\b|\b1\. FC\b|\bSchalke 04\b|\bMainz 05\b|\bDarmstadt 98\b|\bHannover 96\b|\bper 90\b|"
                                 r"\bS\d+\b|\b[Ff]1\b", re.IGNORECASE)


@dataclass(frozen=True)
class Figure:
    text: str
    value: float
    decimals: int


def figures(text: str) -> list[Figure]:
    """Every number a reader would take as a claim. Seasons, dates and scores count as single numbers."""
    text = strip_accents(CITATION.sub(" ", text))
    text = _LIST_MARKER.sub(" ", text)
    text = _NAMES_WITH_NUMBERS.sub(" ", text)
    out: list[Figure] = []

    def take(pattern: re.Pattern[str], convert: Any) -> None:
        nonlocal text
        for m in pattern.finditer(text):
            out.extend(convert(m))
        text = pattern.sub(" ", text)

    take(_ISO_DATE, lambda m: [Figure(m[0], float(int(x)), 0) for x in m.groups()])
    take(_SEASON, lambda m: [Figure(m[0], float(m[1]), 0), Figure(m[0], float(int(m[2][-2:])), 0)])
    take(_COMPOUND, lambda m: [Figure(m[0], float(x), 0) for x in re.split(r"[-–:]", m[0])])
    take(_ORDINAL, lambda m: [Figure(m[0], float(m[1]), 0)])
    # Units glued to the number: 90', 52%, 1.2x, £30m.
    text = re.sub(r"(\d)(?:['’%°]|(?:pp|x|m|km|k|bn)\b)", r"\1 ", text)
    text = re.sub(r"[£$€]\s*(?=\d)", " ", text)
    take(_NUMBER, lambda m: [Figure(m[0].strip(), float(m[1].replace(",", "") + (m[2] or "")), len(m[2] or ".") - 1)])
    return out


def source_values(results: Iterable[ToolResult]) -> set[float]:
    """Numbers found anywhere in the evidence: tables, titles, details and caveats."""
    values: set[float] = set()

    def visit(item: Any) -> None:
        if isinstance(item, bool) or item is None:
            return
        if isinstance(item, int | float):
            values.add(abs(float(item)))
        elif isinstance(item, dict):
            for key, value in item.items():
                visit(str(key))
                visit(value)
        elif isinstance(item, list | tuple | set):
            for value in item:
                visit(value)
        else:
            values.update(f.value for f in figures(str(item)))

    for r in results:
        visit([r.title, r.detail, r.rows, r.notes])
    return values


def unsupported_figures(text: str, results: Iterable[ToolResult]) -> list[str]:
    """Figures in ``text`` that no source contains, allowing for rounding ("12.3" for 12.34, "61%" for 0.614)."""
    known = source_values(results)
    missing = []
    for figure in figures(text):
        tolerance = 0.5 * 10 ** -figure.decimals + 1e-9
        if not any(abs(v - figure.value) <= tolerance or (v <= 1 and abs(100 * v - figure.value) <= tolerance)
                   for v in known):
            missing.append(figure.text)
    return list(dict.fromkeys(missing))


def uncited_claims(text: str) -> list[str]:
    """Paragraphs or bullets that contain figures but no citation."""
    out = []
    for block in re.split(r"\n\s*\n|\n(?=\s*(?:[-*•]|\d+[.)])\s)", text):
        if block.strip().startswith("|") or block.lstrip().startswith("#"):
            continue  # table rows are cited in the sentence that introduces them
        if figures(block) and not CITATION.search(block):
            out.append(block.strip())
    return out
