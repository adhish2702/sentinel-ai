"""The check that figures and citations in a text are backed by query results."""

from __future__ import annotations

import pytest

from nlp_engine.rag.grounding import SourceBook, cited, figures, uncited_claims, unsupported_figures
from nlp_engine.tools.base import ToolResult, failure

EVIDENCE = ToolResult(
    "Mesut Özil, Arsenal, 2015/16", "Season statistics from 35 matches.",
    rows=[{"metric": "Key passes", "value": 4.08, "percentile": 99}, {"metric": "Win probability", "value": 0.614}],
    notes=["Only players with at least 900 minutes are ranked."])


@pytest.mark.parametrize("text", [
    "He made 4.08 key passes per 90 [S1].", "About 4.1 key passes [S1].", "Roughly 4 key passes.", "99th percentile", "a 61% chance",
    "a 61.4% chance", "in 2015/16", "from 35 matches", "at least 900 minutes", "No figures at all.",
    "1. first point\n2. second point", "4.08 per 90 in Ligue 1",
])
def test_supported(text):
    assert unsupported_figures(text, [EVIDENCE]) == []


@pytest.mark.parametrize(("text", "missing"), [
    ("He made 5.2 key passes [S1].", ["5.2"]), ("He scored 19 goals.", ["19"]), ("a 71% chance", ["71"]),
    ("in 2016/17", ["2016/17"]), ("They won 3-1.", ["3-1"]), ("4.12 key passes", ["4.12"]), ("on 2016-05-17", ["2016-05-17"]),
])
def test_invented(text, missing):
    assert unsupported_figures(text, [EVIDENCE]) == missing


def test_thousands_separator():
    assert [f.value for f in figures("1,706 points and 3,179 minutes")] == [1706, 3179]


def test_markers_follow_the_order_of_evidence():
    book = SourceBook()
    other = ToolResult("Other", "Another query.")
    assert [book.add(EVIDENCE), book.add(other), book.add(EVIDENCE)] == ["S1", "S2", "S1"]
    assert [r["id"] for r in book.refs(["S2"])] == ["S2"]
    assert len(book.refs()) == 2
    assert cited("One [S2], two [S1, S2] and three [S4].") == ["S2", "S1", "S4"]


def test_a_failed_query_is_not_evidence():
    book, failed = SourceBook(), failure("not_found", "Nothing", "There is no such player.")
    with pytest.raises(ValueError, match="successful"):
        book.add(failed)
    assert "no such player" in book.for_model(failed)
    assert book.results == []


def test_uncited_claims():
    assert uncited_claims("He scored 5 goals.\n\nHe made 3 assists [S1].\n\nA good season.") == ["He scored 5 goals."]
