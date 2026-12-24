import datetime as dt
import io

import pandas as pd
import pytest

from ml_engine.data.results import clean_results, openfootball_frame, profile_frame, read_results_csv, season_of
from ml_engine.data.team_names import canonical_team

BASE = {"Div": "E0", "Date": "15/08/2025", "HomeTeam": "Liverpool", "AwayTeam": "Bournemouth",
        "FTHG": 4, "FTAG": 2, "FTR": "H", "HS": 19, "AS": 10, "HST": 10, "AST": 3}


def frame(*overrides):
    return pd.DataFrame([{**BASE, **o} for o in overrides])


def test_happy_path_is_typed_and_dated():
    out, report = clean_results(frame({}))
    assert report.ok and report.rows_out == 1
    row = out.iloc[0]
    assert (row.date, row.season, row.result) == (pd.Timestamp("2025-08-15"), "2025/2026", "H")


def test_missing_required_column_is_an_error():
    out, report = clean_results(frame({}).drop(columns="FTHG"))
    assert out.empty and not report.ok
    assert "FTHG" in report.issues[0]["message"]


def test_wrong_result_letter_is_corrected_and_reported():
    out, report = clean_results(frame({"FTR": "A"}))
    assert out.iloc[0].result == "H"
    assert any("corrected" in i["message"] for i in report.issues)


def test_duplicates_keep_the_last_row():
    out, report = clean_results(frame({}, {"FTHG": 5}))
    assert report.duplicates == 1 and out.iloc[0].home_goals == 5


@pytest.mark.parametrize("bad", [
    {"FTHG": None}, {"Date": "not a date"}, {"HomeTeam": None}, {"Div": "XX"}, {"AwayTeam": "Everton FC"},
    {"Date": (dt.date.today() + dt.timedelta(days=30)).strftime("%d/%m/%Y")},
])
def test_untrustworthy_rows_are_dropped_not_guessed(bad):
    out, report = clean_results(frame({}, {"HomeTeam": "Everton", "AwayTeam": "Fulham", **bad}))
    assert len(out) == 1 and out.iloc[0].home_team == "Liverpool"
    assert report.issues


def test_impossible_shot_counts_become_missing():
    out, _ = clean_results(frame({"HS": 3, "HST": 9}))
    assert pd.isna(out.iloc[0].home_shots) and pd.isna(out.iloc[0].home_shots_on_target)
    assert out.iloc[0].away_shots == 10


def test_unplayable_rows_do_not_stop_iso_dates():
    out, _ = clean_results(frame({"Date": "2025-03-04"}))
    assert out.iloc[0].date == pd.Timestamp("2025-03-04")  # never read as 3 April


def test_club_names_are_unified_across_seasons():
    out, _ = clean_results(frame({"HomeTeam": "Tottenham Hotspur FC", "AwayTeam": "Brighton & Hove Albion"}))
    assert (out.iloc[0].home_team, out.iloc[0].away_team) == ("Tottenham Hotspur", "Brighton")
    assert canonical_team("Italy", "Newly Promoted FC") == "Newly Promoted FC"


def test_openfootball_formats():
    payload = {"matches": [
        {"date": "2016-08-13", "team1": "Hull City", "team2": "Leicester City", "score": {"ht": [1, 0], "ft": [2, 1]}},
        {"date": "2016-08-14", "team1": "Arsenal FC", "team2": "Liverpool FC", "score": {"ft": [0, 0]}},
        {"date": "2016-08-14", "team1": "Everton FC", "team2": "Chelsea FC", "score": [1, 3]},
        {"date": "2016-08-15", "team1": "Watford FC", "team2": "Stoke City"},
        {"date": "2016-08-15", "team1": "Burnley FC", "team2": "Stoke City", "status": "cancelled", "score": {}},
    ]}
    raw = openfootball_frame(payload, "E0")
    assert raw["FTR"].tolist() == ["H", "D", "A"]
    assert raw.iloc[1][["HTHG", "HTAG"]].tolist() == [0, 0] and pd.isna(raw.iloc[2]["HTHG"])
    assert clean_results(raw)[1].rows_out == 3
    assert openfootball_frame({"matches": []}, "E0").empty


def test_two_digit_years_and_bom_and_latin1():
    text = "\ufeffDiv,Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR\nSP1,29/08/10,Málaga,Valencia,1,3,A\n"
    for encoding in ("utf-8", "latin-1"):
        payload = io.BytesIO(text.replace("\ufeff", "" if encoding == "latin-1" else "\ufeff").encode(encoding))
        out, report = clean_results(read_results_csv(payload))
        assert report.ok and out.iloc[0].home_team == "Málaga"
        assert out.iloc[0].season == "2010/2011"


def test_season_boundaries_including_the_covid_season():
    assert season_of(pd.Timestamp("2020-08-02")) == "2019/2020"
    assert season_of(pd.Timestamp("2020-08-21")) == "2020/2021"
    assert season_of(pd.Timestamp("2016-05-17")) == "2015/2016"
    assert season_of(pd.Timestamp("2016-08-13")) == "2016/2017"


def test_profile_handles_empty_and_mixed_frames():
    profile = profile_frame(pd.DataFrame({"a": [1, 1, None], "b": ["x", "x", None]}))
    assert profile["duplicates"] == 1
    assert profile["columns"][0]["missing_pct"] == pytest.approx(33.33)
    assert profile["sample"][2] == {"a": None, "b": None}
    assert profile_frame(pd.DataFrame({"a": []}))["columns"][0]["min"] is None
