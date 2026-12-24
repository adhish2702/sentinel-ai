"""Retrieval quality on hand-written questions with known targets.

``python -m nlp_engine.retrieval.evaluate`` prints recall@5 and MRR for every search mode. The
questions were written from the users' side, not copied from passages: they contain nicknames,
missing accents, paraphrases and typing errors. Targets are stable descriptions that are resolved to
document ids at run time, because database ids change when data is loaded again.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from typing import Any

from nlp_engine.retrieval.index import search
from nlp_engine.tools.entities import resolve_player, resolve_team
from nlp_engine.tools.matches import find_match

# (question, target). A target is a document id, or player/team/match details to look up. Alternatives
# are allowed where two passages answer the question equally well.
QUESTIONS: list[tuple[str, tuple]] = [
    # definitions and methods
    ("What is xG?", ("glossary:xg",)),
    ("probability that a shot becomes a goal", ("glossary:xg",)),
    ("Which number tells me how good the chances a player sets up for others are?", ("glossary:xa", "glossary:metric-xa_p90")),
    ("Is a striker who scores more than his chances are worth just lucky?", ("glossary:finishing",)),
    ("How do you measure how hard a team presses?", ("glossary:ppda",)),
    ("What does the 90th percentile mean?", ("glossary:percentile",)),
    ("why are stats divided by minutes played", ("glossary:per90",)),
    ("How is team strength rated over time?", ("glossary:elo",)),
    ("Can I compare the rating of a Spanish club with an English one?", ("glossary:elo",)),
    ("What do the bars next to a prediction that push it up or down mean?", ("glossary:shap",)),
    ("If the model says 60 percent, does it happen 60 percent of the time?", ("glossary:calibration",)),
    ("Does the model peek at future matches when it is trained?", ("method:evaluation",)),
    ("Does the prediction know about injuries and suspensions?", ("method:limits",)),
    ("Can I use this to make money at the bookmaker?", ("method:betting",)),
    ("How is a player's mark out of ten in a match calculated?", ("method:rating",)),
    ("How do you calculate the score from 0 to 100 for a season?", ("method:score",)),
    ("Where does your data come from and may I use it commercially?", ("method:sources",)),
    ("Why is the final league table slightly different from the official one?", ("method:tables",)),
    ("How do you find players who are alike?", ("method:similarity",)),
    ("Which seasons and leagues are included?", ("method:coverage",)),
    ("Does the video tool recognise who a player is?", ("method:video",)),
    ("Why are there no Bundesliga players?", ("method:sources", "method:coverage")),
    # players
    ("Özil creative midfielder Arsenal", ("player", "Mesut Özil")),
    ("N'Golo Kante ball winning Leicester", ("player", "N'Golo Kanté")),
    ("How did Zlatan Ibrahimovic play for Paris?", ("player", "Zlatan Ibrahimovic")),
    ("Jamie Vardy season profile", ("player", "Jamie Vardy")),
    ("What are Luis Suarez's strengths at Barcelona?", ("player", "Luis Suárez")),
    ("Higuain Napoli goals", ("player", "Gonzalo Higuaín")),
    ("How good was the Juventus midfielder Pogba?", ("player", "Paul Pogba")),
    ("Kevin de Bruyne passing Manchester City", ("player", "Kevin De Bruyne")),
    # team seasons
    ("How did Leicester win the title in 2015/16?", ("team", "Leicester City", "2015/2016")),
    ("Man Utd league finish 2012/13", ("team", "Manchester United", "2012/2013")),
    ("Barcelona 2015/16 season points and goals", ("team", "Barcelona", "2015/2016")),
    ("Where did Juventus end up in 2019/20?", ("team", "Juventus", "2019/2020")),
    ("Liverpool champions 2019/20", ("team", "Liverpool", "2019/2020")),
    ("PSG Ligue 1 2015/16 record", ("team", "Paris Saint-Germain", "2015/2016")),
    # matches
    ("Real Madrid 0-4 Barcelona", ("match", "Real Madrid", "Barcelona", (0, 4))),
    ("Leicester away win at Manchester City 3-1", ("match", "Manchester City", "Leicester City", (1, 3))),
    ("Tottenham against Leicester at White Hart Lane, Huth header", ("match", "Tottenham Hotspur", "Leicester City", (0, 1))),
    ("Arsenal beat Leicester 2-1 with a late Welbeck goal", ("match", "Arsenal", "Leicester City", (2, 1))),
    ("Chelsea Tottenham 2-2 draw May 2016", ("match", "Chelsea", "Tottenham Hotspur", (2, 2))),
    ("Norwich Liverpool nine goals 4-5", ("match", "Norwich City", "Liverpool", (4, 5))),
]

MODES: dict[str, dict[str, Any]] = {
    "dense": {"mode": "dense", "rerank": False}, "lexical (BM25)": {"mode": "lexical"},
    "hybrid": {"mode": "hybrid", "rerank": False}, "hybrid + rerank": {"mode": "hybrid", "rerank": True},
}


def resolve(target: tuple) -> set[str]:
    """Document ids that count as a hit. Raises if the target is not in the database."""
    if target[0] == "player":
        found = resolve_player(target[1]).match
        if found is None:
            raise LookupError(f"No unique player {target[1]}")
        return {f"player:{found.id}"}
    if target[0] == "team":
        club = resolve_team(target[1]).match
        if club is None:
            raise LookupError(f"No unique team {target[1]}")
        return {f"team:{club.id}:{target[2]}"}
    if target[0] == "match":
        found = find_match(target[1], target[2], season="2015/2016", score=target[3])
        hits = [m for m in found.facts.get("matches", []) if m.home_goals == target[3][0]]
        if not hits:
            raise LookupError(f"No match {target}")
        return {f"match:{hits[0].id}"}
    return set(target)


def evaluate(run: Callable[..., list[dict[str, Any]]] = search, k: int = 5, depth: int = 20) -> dict[str, Any]:
    targets = [(q, resolve(t)) for q, t in QUESTIONS]
    report: dict[str, Any] = {"questions": len(targets), "modes": {}, "misses": {}}
    run(targets[0][0], k=1, rerank=True)  # load the models before timing
    for name, options in MODES.items():
        ranks, started = [], time.perf_counter()
        for question, wanted in targets:
            ids = [hit["id"] for hit in run(question, k=depth, **options)]
            ranks.append(next((i for i, d in enumerate(ids, start=1) if d in wanted), None))
        elapsed = time.perf_counter() - started
        report["modes"][name] = {
            f"recall@{k}": round(sum(r is not None and r <= k for r in ranks) / len(ranks), 3),
            "recall@1": round(sum(r == 1 for r in ranks) / len(ranks), 3),
            "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 3),
            "ms_per_query": round(1000 * elapsed / len(ranks)),
        }
        report["misses"][name] = [q for (q, _), r in zip(targets, ranks, strict=True) if r is None or r > k]
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare dense, lexical, hybrid and reranked retrieval.")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args()
    report = evaluate()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    print(f"{report['questions']} questions\n\n| Mode | Recall@5 | Recall@1 | MRR | ms per query |\n| --- | --- | --- | --- | --- |")
    for name, row in report["modes"].items():
        print(f"| {name} | {row['recall@5']:.3f} | {row['recall@1']:.3f} | {row['mrr']:.3f} | {row['ms_per_query']} |")
    for name, questions in report["misses"].items():
        print(f"\nMissed by {name}: " + ("; ".join(questions) or "none"))


if __name__ == "__main__":
    main()
