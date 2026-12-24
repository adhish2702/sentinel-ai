"""Schema validation, cleaning and de-duplication for match results.

The same functions back the bulk ingestion and the admin "dataset upload" feature.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ml_engine.data.team_names import canonical_team

REQUIRED = {"Div": "division", "Date": "date", "HomeTeam": "home_team", "AwayTeam": "away_team",
            "FTHG": "home_goals", "FTAG": "away_goals", "FTR": "result"}
OPTIONAL = {"HTHG": "home_goals_ht", "HTAG": "away_goals_ht", "HS": "home_shots", "AS": "away_shots",
            "HST": "home_shots_on_target", "AST": "away_shots_on_target", "HC": "home_corners",
            "AC": "away_corners", "HF": "home_fouls", "AF": "away_fouls", "HY": "home_yellows",
            "AY": "away_yellows", "HR": "home_reds", "AR": "away_reds", "Referee": "referee"}
INT_COLUMNS = ["home_goals", "away_goals", *[v for v in OPTIONAL.values() if v != "referee"]]
DIVISION_COUNTRY = {"E0": "England", "SP1": "Spain", "I1": "Italy", "D1": "Germany", "F1": "France"}
KNOWN_DIVISIONS = set(DIVISION_COUNTRY)


@dataclass
class ValidationReport:
    rows_in: int = 0
    rows_out: int = 0
    duplicates: int = 0
    issues: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue["severity"] == "error" for issue in self.issues)

    def add(self, severity: str, message: str, rows: int = 0) -> None:
        self.issues.append({"severity": severity, "message": message, "rows": int(rows)})


def season_of(date: pd.Timestamp) -> str:
    # 2019/20 was completed in August 2020, before any 2020/21 fixture in these leagues,
    # so the cut-off is 10 August except for that year.
    if date.year == 2020 and date.month == 8 and date.day < 20:
        return "2019/2020"
    start = date.year if date.month >= 8 else date.year - 1
    return f"{start}/{start + 1}"


def clean_results(raw: pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """Return a tidy frame plus a report. Rows that cannot be trusted are dropped and counted."""
    report = ValidationReport(rows_in=len(raw))
    raw = raw.rename(columns=lambda c: str(c).replace("\ufeff", "").replace("ï»¿", "").strip())
    missing = [c for c in REQUIRED if c not in raw.columns]
    if missing:
        report.add("error", f"Missing required columns: {', '.join(missing)}")
        return pd.DataFrame(), report

    raw = raw.dropna(how="all")
    out = pd.DataFrame({new: raw[old] for old, new in REQUIRED.items()})
    for old, new in OPTIONAL.items():
        out[new] = raw[old] if old in raw.columns else pd.NA

    text = out["date"].astype("string").str.strip()
    iso = pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")
    out["date"] = iso.fillna(pd.to_datetime(text.where(iso.isna()), format="mixed", dayfirst=True, errors="coerce"))
    for col in INT_COLUMNS:
        out[col] = pd.to_numeric(out[col], errors="coerce")
        negative = out[col] < 0
        if negative.any():
            report.add("warning", f"Negative values in {col} set to missing", negative.sum())
            out.loc[negative, col] = float("nan")
    for col in ("division", "home_team", "away_team", "result", "referee"):
        out[col] = out[col].astype("string").str.strip()

    essential = ["division", "date", "home_team", "away_team", "home_goals", "away_goals"]
    bad = out[essential].isna().any(axis=1)
    if bad.any():
        report.add("warning", "Rows without a date, team or score were dropped", bad.sum())
        out = out[~bad]
    unknown = ~out["division"].isin(KNOWN_DIVISIONS)
    if unknown.any():
        codes = ", ".join(sorted(out.loc[unknown, "division"].unique())[:5])
        report.add("warning", f"Unsupported division codes were dropped: {codes}", unknown.sum())
        out = out[~unknown]
    countries = out["division"].map(DIVISION_COUNTRY)
    for col in ("home_team", "away_team"):
        out[col] = [canonical_team(c, t) for c, t in zip(countries, out[col], strict=True)]
    same = out["home_team"] == out["away_team"]
    if same.any():
        report.add("warning", "Rows where a team plays itself were dropped", same.sum())
        out = out[~same]
    future = out["date"] > pd.Timestamp.today() + pd.Timedelta(days=1)
    if future.any():
        report.add("warning", "Rows dated in the future were dropped", future.sum())
        out = out[~future]

    if out.empty:
        report.add("error", "No valid rows remain after validation")
        return out, report

    derived = pd.Series("D", index=out.index)
    derived[out["home_goals"] > out["away_goals"]] = "H"
    derived[out["home_goals"] < out["away_goals"]] = "A"
    wrong = out["result"].fillna("") != derived
    if wrong.any():
        report.add("warning", "Result letter disagreed with the score and was corrected", wrong.sum())
    out["result"] = derived
    out["season"] = out["date"].map(season_of)

    for side in ("home", "away"):
        impossible = out[f"{side}_shots_on_target"] > out[f"{side}_shots"]
        if impossible.any():
            report.add("warning", f"{side} shots on target exceeded shots; both set to missing", impossible.sum())
            out.loc[impossible, [f"{side}_shots_on_target", f"{side}_shots"]] = float("nan")

    key = ["division", "season", "home_team", "away_team"]
    duplicated = out.duplicated(key, keep="last")
    report.duplicates = int(duplicated.sum())
    if report.duplicates:
        report.add("warning", "Duplicate fixtures removed (last row kept)", report.duplicates)
        out = out[~duplicated]
    out = out.sort_values("date").reset_index(drop=True)
    report.rows_out = len(out)
    return out, report


def read_results_csv(path_or_buffer) -> pd.DataFrame:
    try:
        return pd.read_csv(path_or_buffer, encoding="utf-8-sig", on_bad_lines="warn", low_memory=False)
    except UnicodeDecodeError:
        if hasattr(path_or_buffer, "seek"):
            path_or_buffer.seek(0)
        return pd.read_csv(path_or_buffer, encoding="latin-1", on_bad_lines="warn", low_memory=False)


def openfootball_frame(payload: dict, division: str) -> pd.DataFrame:
    """Convert one openfootball season file to the column names of a results CSV."""
    matches = payload.get("matches") or [m for r in payload.get("rounds", []) for m in r["matches"]]
    rows = []
    for match in matches:
        score = match.get("score") or {}
        full, half = (score, None) if isinstance(score, list) else (score.get("ft"), score.get("ht"))
        if not full:
            continue  # not played yet, or cancelled
        if half is None and full == [0, 0]:
            half = [0, 0]  # the source omits the half-time score of goalless matches
        half = half or [None, None]
        rows.append({
            "Div": division, "Date": match["date"], "HomeTeam": match["team1"], "AwayTeam": match["team2"],
            "FTHG": full[0], "FTAG": full[1], "FTR": "H" if full[0] > full[1] else "A" if full[0] < full[1] else "D",
            "HTHG": half[0], "HTAG": half[1],
        })
    return pd.DataFrame(rows, columns=["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "FTR", "HTHG", "HTAG"])


def profile_frame(frame: pd.DataFrame, sample_rows: int = 5) -> dict:
    """Column level summary used by the dataset inspector."""
    columns = []
    for name in frame.columns[:200]:
        series = frame[name]
        numeric = pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
        columns.append({
            "name": str(name), "dtype": str(series.dtype),
            "missing_pct": round(100 * float(series.isna().mean()), 2) if len(series) else 0.0,
            "unique": int(series.nunique()),
            "min": float(series.min()) if numeric and series.notna().any() else None,
            "max": float(series.max()) if numeric and series.notna().any() else None,
            "mean": round(float(series.mean()), 4) if numeric and series.notna().any() else None,
        })
    sample = frame.head(sample_rows).astype("object").where(frame.head(sample_rows).notna(), None)
    return {"columns": columns, "duplicates": int(frame.duplicated().sum()),
            "sample": [{str(k): (v if isinstance(v, (int, float, bool, type(None))) else str(v))
                        for k, v in row.items()} for row in sample.to_dict("records")]}
