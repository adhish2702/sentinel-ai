"""Load raw files into PostgreSQL and export versioned parquet snapshots.

Usage: python -m ml_engine.data.ingest [--only results|events|export] [--workers 6]

Idempotent: results are upserted on the fixture key and event data is replaced per match.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ml_engine.data.download import LEAGUES
from ml_engine.data.events import (
    GRID_X,
    GRID_Y,
    empty_grid,
    load_gz,
    match_label,
    position_group,
    process_match,
)
from ml_engine.data.results import DIVISION_COUNTRY, clean_results, openfootball_frame
from shared.config import get_settings
from shared.db import get_engine, session_scope
from shared.db.models import (
    STAT_COLUMNS,
    Competition,
    Dataset,
    Match,
    MatchTeamAnalysis,
    Player,
    PlayerMatchStats,
    PlayerSeasonStats,
    Shot,
    Team,
)

log = logging.getLogger("sentinel.ingest")

STATSBOMB_COMPETITION = {"E0": 2, "SP1": 11, "I1": 12, "F1": 7}
MATCH_FIELDS = [
    "home_goals", "away_goals", "home_goals_ht", "away_goals_ht", "home_shots", "away_shots",
    "home_shots_on_target", "away_shots_on_target", "home_corners", "away_corners", "home_fouls",
    "away_fouls", "home_yellows", "away_yellows", "home_reds", "away_reds",
]

NULLABLE_FIELDS = {*MATCH_FIELDS[2:], "referee"}


# ---------------------------------------------------------------------------------- results ---
def _ensure_competitions(session: Session) -> dict[str, int]:
    for code, name in LEAGUES.items():
        session.execute(
            insert(Competition)
            .values(code=code, name=name, country=DIVISION_COUNTRY[code], statsbomb_id=STATSBOMB_COMPETITION.get(code))
            .on_conflict_do_nothing(index_elements=["code"])
        )
    return dict(session.execute(select(Competition.code, Competition.id)).all())


def _ensure_teams(session: Session, frame: pd.DataFrame) -> dict[tuple[str, str], int]:
    wanted = {(DIVISION_COUNTRY[d], t) for side in ("home_team", "away_team")
              for d, t in frame[["division", side]].drop_duplicates().itertuples(index=False)}
    known = {(c, s): i for i, c, s in session.execute(select(Team.id, Team.country, Team.source_name))}
    for country, source in sorted(wanted - known.keys()):
        session.add(Team(name=source, source_name=source, country=country))
    session.flush()
    return {(c, s): i for i, c, s in session.execute(select(Team.id, Team.country, Team.source_name))}


def _none(value):
    return None if pd.isna(value) else value


def upsert_results(session: Session, frame: pd.DataFrame) -> int:
    """Insert or update a cleaned results frame (see ``clean_results``). Returns the row count."""
    competitions, teams = _ensure_competitions(session), _ensure_teams(session, frame)
    rows = []
    for r in frame.to_dict("records"):
        country = DIVISION_COUNTRY[r["division"]]
        row = {
            "competition_id": competitions[r["division"]], "season": r["season"], "date": r["date"].date(),
            "home_team_id": teams[(country, r["home_team"])], "away_team_id": teams[(country, r["away_team"])],
            "result": r["result"], "referee": _none(r["referee"]),
            **{k: None if pd.isna(r[k]) else int(r[k]) for k in MATCH_FIELDS},
        }
        rows.append(row)
    key = ["competition_id", "season", "home_team_id", "away_team_id"]
    for start in range(0, len(rows), 1000):
        statement = insert(Match).values(rows[start:start + 1000])
        # a plain results file has no match statistics: keep the event-derived values already stored
        update = {
            c: func.coalesce(statement.excluded[c], getattr(Match, c)) if c in NULLABLE_FIELDS else statement.excluded[c]
            for c in rows[0] if c not in key
        }
        session.execute(statement.on_conflict_do_update(index_elements=key, set_=update))
    return len(rows)


def ingest_results() -> dict:
    root = get_settings().raw_dir / "openfootball"
    files = sorted(root.glob("*/*.json"))
    if not files:
        raise SystemExit(f"No results files under {root}. Run: python -m ml_engine.data.download --only results")
    frames, issues, duplicates, rows_in = [], Counter(), 0, 0
    for path in files:
        frame, report = clean_results(openfootball_frame(json.loads(path.read_text(encoding="utf-8")), path.stem))
        rows_in += report.rows_in
        duplicates += report.duplicates
        for issue in report.issues:
            issues[f"[{issue['severity']}] {issue['message']}"] += issue["rows"]
        if not report.ok:
            log.warning("%s rejected: %s", path, report.issues)
            continue
        frames.append(frame)
    merged = pd.concat(frames, ignore_index=True)
    with session_scope() as session:
        count = upsert_results(session, merged)
        _register_dataset(
            session, name="European league results 2010/11 to 2026/27 (openfootball)", kind="match_results",
            source="https://github.com/openfootball/football.json", rows=count, path=root,
            licence="Public domain (CC0 1.0): free to use without restriction.",
            profile={"files": len(files), "rows_in": rows_in, "duplicates": duplicates,
                     "issues": [{"message": k, "rows": v} for k, v in issues.items()]},
        )
    return {"files": len(files), "matches": count, "issues": dict(issues)}


# ----------------------------------------------------------------------------------- events ---
def link_teams(session: Session, meta: list[dict], competition_id: int, season: str) -> dict[int, int]:
    """Match StatsBomb team ids to our teams by voting on fixtures with the same date and score.

    Names differ between providers, but a 38-round schedule identifies each club uniquely.
    """
    ours = defaultdict(list)
    for m in session.scalars(select(Match).where(Match.competition_id == competition_id, Match.season == season)):
        ours[(m.date, m.home_goals, m.away_goals)].append((m.home_team_id, m.away_team_id))
    votes: dict[int, Counter] = defaultdict(Counter)
    for m in meta:
        day = pd.Timestamp(m["match_date"]).date()
        for home, away in ours.get((day, m["home_score"], m["away_score"]), []):
            votes[m["home_team"]["home_team_id"]][home] += 1
            votes[m["away_team"]["away_team_id"]][away] += 1
    mapping = {sb: counter.most_common(1)[0][0] for sb, counter in votes.items()}
    if len(set(mapping.values())) != len(mapping):
        raise ValueError(f"Ambiguous team linkage in competition {competition_id}: {mapping}")
    return mapping


def _process(path: str) -> tuple[int, dict | None, str | None]:
    event_path = Path(path)
    match_id = int(event_path.name.split(".")[0])
    try:
        lineup_path = event_path.parents[1] / "lineups" / event_path.name
        return match_id, process_match(load_gz(event_path), load_gz(lineup_path)), None
    except Exception as exc:  # one corrupt file must not abort the season; it is reported
        return match_id, None, f"{type(exc).__name__}: {exc}"


def ingest_events(workers: int = 6) -> dict:
    root = get_settings().events_dir
    season = "2015/2016"
    players: dict[int, dict] = {}
    position_minutes: dict[int, Counter] = defaultdict(Counter)
    season_rows: dict[tuple, dict] = {}
    loaded, errors, unmatched, score_conflicts = 0, {}, [], []

    with session_scope() as session, ProcessPoolExecutor(workers) as pool:
        sb_to_comp = {sb: i for i, sb in session.execute(select(Competition.id, Competition.statsbomb_id)) if sb}
        if not sb_to_comp:
            raise SystemExit("Load results first: python -m ml_engine.data.ingest --only results")
        session.execute(delete(PlayerSeasonStats).where(PlayerSeasonStats.season == season))
        for index in sorted((root / "matches").glob("*.json")):
            meta = json.loads(index.read_text(encoding="utf-8"))
            comp_id = sb_to_comp[int(index.stem.split("_")[0])]
            team_map = link_teams(session, meta, comp_id, season)
            for sb, ours in team_map.items():
                session.get(Team, ours).statsbomb_id = sb
            fixtures = {(m.home_team_id, m.away_team_id): m for m in session.scalars(
                select(Match).where(Match.competition_id == comp_id, Match.season == season))}
            by_id = {m["match_id"]: m for m in meta}
            paths = [str(p) for p in (root / "events" / f"{i}.json.gz" for i in by_id) if p.exists()]
            log.info("%s: %d matches, %d teams linked", index.stem, len(paths), len(team_map))

            player_rows, shot_rows, team_rows, match_ids = [], [], [], []
            for sb_id, data, error in pool.map(_process, paths, chunksize=8):
                if error:
                    errors[sb_id] = error
                    continue
                info = by_id[sb_id]
                home = team_map[info["home_team"]["home_team_id"]]
                away = team_map[info["away_team"]["away_team_id"]]
                match = fixtures.get((home, away))
                if match is None:
                    unmatched.append(sb_id)
                    continue
                match_ids.append(match.id)
                match.statsbomb_id = sb_id
                match.stadium = match_label(info, "stadium")
                h, a = (data["teams"][info["home_team"]["home_team_id"]], data["teams"][info["away_team"]["away_team_id"]])
                match.home_xg, match.away_xg = h["xg"], a["xg"]
                match.home_possession, match.away_possession = h["possession"], a["possession"]
                match.referee = match_label(info, "referee")
                for stat in ("shots", "shots_on_target", "corners", "fouls", "yellows", "reds"):
                    setattr(match, f"home_{stat}", h[stat])
                    setattr(match, f"away_{stat}", a[stat])
                if (match.home_goals, match.away_goals) != (info["home_score"], info["away_score"]):
                    score_conflicts.append(sb_id)
                for sb_team, t in data["teams"].items():
                    team_rows.append({"match_id": match.id, "team_id": team_map[sb_team], **{
                        k: t[k] for k in ("formation", "passes", "pass_accuracy", "pressures", "ppda", "pass_network", "touch_grid")}})
                known = set()
                for p in data["players"]:
                    pid, team_id = p["player_id"], team_map[p["team_sb_id"]]
                    known.add(pid)
                    players[pid] = {"id": pid, "name": p["name"], "short_name": p["short_name"], "country": p["country"]}
                    position_minutes[pid][p["position"]] += p["minutes"]
                    values = {c: (p["stats"][c] if c in {"xg", "npxg", "xa", "carry_distance", "xg_faced"} else int(p["stats"][c]))
                              for c in STAT_COLUMNS}
                    player_rows.append({"player_id": pid, "match_id": match.id, "team_id": team_id,
                                        "position": p["position"], "started": p["started"], "minutes": p["minutes"], **values})
                    agg = season_rows.setdefault((pid, comp_id), {
                        "teams": Counter(), "positions": Counter(), "matches": 0, "starts": 0, "minutes": 0.0,
                        "grid": empty_grid(), "stats": Counter()})
                    agg["teams"][team_id] += p["minutes"]
                    agg["positions"][p["position"]] += p["minutes"]
                    agg["matches"] += p["minutes"] > 0
                    agg["starts"] += p["started"]
                    agg["minutes"] += p["minutes"]
                    agg["stats"].update(values)
                    for i in range(GRID_X):
                        for j in range(GRID_Y):
                            agg["grid"][i][j] += p["grid"][i][j]
                for s in data["shots"]:
                    s = dict(s)
                    s["team_id"], s["match_id"] = team_map[s.pop("team_sb_id")], match.id
                    if s["assist_player_id"] not in known:
                        s["assist_player_id"] = None
                    shot_rows.append(s)
                loaded += 1

            _upsert_players(session, players, position_minutes)
            for model in (PlayerMatchStats, Shot, MatchTeamAnalysis):
                session.execute(delete(model).where(model.match_id.in_(match_ids)))
            for model, rows in ((PlayerMatchStats, player_rows), (Shot, shot_rows), (MatchTeamAnalysis, team_rows)):
                for start in range(0, len(rows), 1000):
                    session.execute(insert(model), rows[start:start + 1000])

        rows = []
        for (pid, comp_id), agg in season_rows.items():
            total = sum(map(sum, agg["grid"]))
            position = agg["positions"].most_common(1)[0][0]
            rows.append({
                "player_id": pid, "competition_id": comp_id, "season": season,
                "team_id": agg["teams"].most_common(1)[0][0], "position": position,
                "position_group": position_group(position), "matches": agg["matches"], "starts": agg["starts"],
                "minutes": round(agg["minutes"], 1),
                "touch_grid": [[round(v / total, 6) for v in row] for row in agg["grid"]] if total else None,
                **{c: agg["stats"][c] for c in STAT_COLUMNS},
            })
        for start in range(0, len(rows), 500):
            session.execute(insert(PlayerSeasonStats), rows[start:start + 500])
        _register_dataset(
            session, name="StatsBomb Open Data 2015/16 (Premier League, La Liga, Serie A, Ligue 1)",
            kind="event_data", source="https://github.com/statsbomb/open-data", rows=loaded, path=None,
            licence="StatsBomb Public Data User Agreement: research and analysis only, attribution required, no commercial use, no redistribution of the data.",
            profile={"matches": loaded, "players": len(players), "errors": errors, "unmatched": unmatched,
                     "score_conflicts": score_conflicts},
        )
    return {"matches": loaded, "players": len(players), "errors": errors, "unmatched": unmatched,
            "score_conflicts": score_conflicts}


def _upsert_players(session: Session, players: dict, position_minutes: dict) -> None:
    rows = []
    for pid, person in players.items():
        position = position_minutes[pid].most_common(1)[0][0]
        rows.append({**person, "position": position, "position_group": position_group(position)})
    for start in range(0, len(rows), 1000):
        statement = insert(Player).values(rows[start:start + 1000])
        session.execute(statement.on_conflict_do_update(index_elements=["id"], set_={
            c: statement.excluded[c] for c in ("name", "short_name", "country", "position", "position_group")}))


# ----------------------------------------------------------------------------------- export ---
def _register_dataset(session: Session, *, name, kind, source, rows, path, licence, profile) -> None:
    row = session.scalar(select(Dataset).where(Dataset.name == name, Dataset.origin == "builtin"))
    if row is None:
        row = Dataset(name=name, kind=kind, origin="builtin", status="ingested")
        session.add(row)
    row.source_url, row.row_count, row.licence, row.profile = source, rows, licence, profile
    row.stored_path = str(path) if path else None
    if path:
        row.size_bytes = sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file())


EXPORTS = {
    "matches": """
        select m.*, c.code as division, c.name as competition, h.name as home_team, a.name as away_team
        from matches m join competitions c on c.id = m.competition_id
        join teams h on h.id = m.home_team_id join teams a on a.id = m.away_team_id order by m.date, m.id""",
    "shots": "select * from shots order by match_id, period, minute, second, id",
    "player_match_stats": """
        select s.*, p.position_group, m.date, m.competition_id from player_match_stats s
        join players p on p.id = s.player_id join matches m on m.id = s.match_id order by s.match_id, s.player_id""",
    "player_season_stats": """
        select s.*, p.name, p.short_name, p.country, t.name as team, c.name as competition
        from player_season_stats s join players p on p.id = s.player_id join teams t on t.id = s.team_id
        join competitions c on c.id = s.competition_id order by s.id""",
}


def export_processed() -> dict:
    out = get_settings().processed_dir
    out.mkdir(parents=True, exist_ok=True)
    rows, digest = {}, hashlib.sha256()
    with get_engine().connect() as connection:
        for name, query in EXPORTS.items():
            frame = pd.read_sql(text(query), connection)
            if name == "shots":
                frame["id"] = frame["id"].astype(str)  # parquet has no uuid type
            if "touch_grid" in frame:
                frame["touch_grid"] = frame["touch_grid"].map(lambda v: None if v is None else json.dumps(v))
            path = out / f"{name}.parquet"
            frame.to_parquet(path, index=False)
            rows[name] = len(frame)
            digest.update(path.read_bytes())
    meta = {"data_version": digest.hexdigest()[:12], "rows": rows}
    (out / "metadata.json").write_text(json.dumps(meta, indent=2))
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["results", "events", "export"])
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    get_settings().ensure_dirs()
    if args.only in (None, "results"):
        log.info("results: %s", ingest_results())
    if args.only in (None, "events"):
        log.info("events: %s", ingest_events(args.workers))
    log.info("export: %s", export_processed())
    with session_scope() as session:
        log.info("matches in database: %s", session.scalar(select(func.count()).select_from(Match)))


if __name__ == "__main__":
    main()
