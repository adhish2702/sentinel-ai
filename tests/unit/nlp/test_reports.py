"""Reports are drafted by code. A language model may only change the wording."""

from __future__ import annotations

import pytest

from nlp_engine.chatbot.reports import changed, match_summary, scouting_report
from nlp_engine.providers import Step
from tests.integration.seed import OZIL, SEASON_ID, SUBSTITUTE

pytestmark = pytest.mark.usefixtures("world")


def test_a_match_report_states_the_result_and_cites_it():
    report = match_summary(1)
    assert report["title"] == "Match report: Arsenal 2-0 Brighton, 8 August 2015"
    assert "## Key numbers" in report["content"]
    assert report["sources"][0]["id"] == "S1"


def test_a_match_without_events_says_so():
    content = match_summary(2)["content"]
    assert "Only the result is known" in content
    assert "## Key numbers" not in content


def test_a_player_report_uses_the_stored_season():
    content = scouting_report(SEASON_ID[OZIL])["content"]
    assert "1,800 minutes, 4 goals (3 xG) and 10 assists (8 xA) [S1]" in content
    assert "says nothing about age, injuries, contract, price or character" in content


def test_too_few_minutes_give_no_judgement():
    content = scouting_report(SEASON_ID[SUBSTITUTE])["content"]
    assert "fewer than 900 minutes" in content
    assert "## Strengths" not in content


def test_unknown_ids():
    with pytest.raises(LookupError):
        match_summary(999_999)
    with pytest.raises(LookupError):
        scouting_report(999_999)


def test_a_reworded_report_is_kept_only_if_the_figures_survive(scripted):
    draft = match_summary(1)["content"]
    kept = match_summary(1, provider=scripted(Step(text=draft.replace("Team statistics of the match", "The numbers of the match"))))
    assert "The numbers of the match" in kept["content"]
    assert not kept["is_fallback"]
    discarded = match_summary(1, provider=scripted(Step(text=draft.replace("2-0", "3-0"))))
    assert "3-0" not in discarded["content"]
    assert "was discarded because it changed figures" in discarded["content"]
    assert discarded["is_fallback"]


def test_changed():
    assert changed("## A\n12 goals [S1]", "## A\nTwelve or 12 goals [S1]") is None
    assert changed("## A\n12 goals [S1]", "## B\n13 goals [S2]") == "changed figures, changed citations and changed the headings"
