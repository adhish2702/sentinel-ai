"""Fixed sentence patterns that turn query results into prose. Every figure is copied from the result it cites."""

from __future__ import annotations

from typing import Any

from nlp_engine.text import join_words, number, ordinal, plural, short_season, singular, the_league
from nlp_engine.tools import store
from nlp_engine.tools.base import ToolResult
from nlp_engine.tools.matches import goal_phrase, match_name, reasons
from nlp_engine.tools.players import GROUP_NAMES, label_in_text, percentile_phrase
from nlp_engine.tools.rankings import measure_values
from nlp_engine.tools.teams import day

MODEL_NAMES = {"xg": "Expected goals (xG) model", "form sequence": "Form sequence model", "role cnn": "Player role model"}
EVEN = 0.15  # points per game: smaller gaps over ten matches are noise


def mark(marker: str) -> str:
    return f" [{marker}]"


def notes(*results: ToolResult) -> str:
    """Caveats as one closing paragraph, without repeats."""
    unique = list(dict.fromkeys(n for r in results for n in r.notes))
    return f"_{' '.join(unique)}_" if unique else ""


def metric_line(metric: dict[str, Any]) -> str:
    """"Key passes: 3.61 per 90, 98th percentile"."""
    unit = "%" if metric["unit"] == "%" else " per 90"
    rank = f", {ordinal(metric['percentile'])} percentile" if metric["percentile"] is not None else ""
    return f"{metric['metric']}: {number(metric['value'])}{unit}{rank}"


# ----------------------------------------------------------------------------------- players -----
def season_line(result: ToolResult, marker: str) -> str:
    s = result.facts["summary"]
    if s["position_group"] == "GK":  # goals and assists say nothing about a goalkeeper
        return (f"**{s['player']}** played {s['position'].lower()} for {s['team']} in {the_league(s['league'])} {s['season']}: "
                f"{plural(s['matches'], 'match', 'matches')} and {s['minutes']:,} minutes{mark(marker)}.")
    penalties = f", {plural(s['penalty_goals'], 'penalty', 'penalties')} included" if s["penalty_goals"] else ""
    return (f"**{s['player']}** played {s['position'].lower()} for {s['team']} in {the_league(s['league'])} {s['season']}: "
            f"{plural(s['matches'], 'match', 'matches')}, {s['minutes']:,} minutes, {plural(s['goals'], 'goal')} "
            f"({number(s['xg'])} xG{penalties}) and {plural(s['assists'], 'assist')} ({number(s['xa'])} xA){mark(marker)}.")


def player_profile(result: ToolResult, marker: str) -> str:
    s, strong, weak = result.facts["summary"], result.facts["strengths"], result.facts["weaknesses"]
    parts = [season_line(result, marker)]
    group = GROUP_NAMES[s["position_group"]]
    if strong:
        parts.append(f"Among {group} he stood out for {join_words([percentile_phrase(m) for m in strong[:4]])}{mark(marker)}.")
    if weak:
        parts.append(f"He ranked low for {join_words([percentile_phrase(m) for m in weak[:3]])}{mark(marker)}.")
    extra = []
    if s["performance_score"] is not None:
        extra.append(f"his performance score is {number(s['performance_score'], 1)} out of 100")
    if s["playing_style"]:
        extra.append(f"his statistics fit the style \"{s['playing_style']}\"")
    if extra:
        text = join_words(extra)
        parts.append(f"{text[0].upper()}{text[1:]}{mark(marker)}.")
    return "\n\n".join(parts)


def strengths_and_weaknesses(result: ToolResult, marker: str) -> str:
    s, strong, weak = result.facts["summary"], result.facts["strengths"], result.facts["weaknesses"]
    if not any(m["percentile"] is not None for m in result.facts["metrics"]):
        return season_line(result, marker)
    group = GROUP_NAMES[s["position_group"]]
    lines = [f"**{s['player']}** ({s['team']}, {s['season']}), compared with {group} who played at least "
             f"{store.MIN_MINUTES} minutes{mark(marker)}:"]
    if strong:
        lines.append("**Strengths**\n" + "\n".join(f"- {metric_line(m)}" for m in strong[:6]))
    else:
        lines.append("**Strengths**\n- No metric in the top quarter of his position group.")
    if weak:
        lines.append("**Weaknesses**\n" + "\n".join(f"- {metric_line(m)}" for m in weak[:5]))
    else:
        lines.append("**Weaknesses**\n- No metric in the bottom 30 percent of his position group.")
    lines.append("A low rank can reflect his role in the team as much as his ability.")
    return "\n\n".join(lines)


def player_metric(result: ToolResult, marker: str) -> str:
    f = result.facts
    s, total, rate = f["summary"], f["total"], f["rate"]
    lead = f"**{s['player']}** ({s['team']}, {s['league']} {s['season']})"
    parts = []
    if total is not None:
        # "24 goals", but "performance score 86.9"
        said = f"{f['label']} {number(total)}" if "score" in f["label"] else f"{number(total)} {singular(f['label']) if total == 1 else f['label']}"
        parts.append(f"{lead}: {said} in {plural(s['matches'], 'match', 'matches')} and "
                     f"{s['minutes']:,} minutes{mark(marker)}.")
    if rate:
        text = f"{metric_line(rate)}{mark(marker)}."
        parts.append(text if parts else f"{lead}: {text[0].lower() if text[1].islower() else text[0]}{text[1:]}")
    return "\n\n".join(parts)


def comparison(result: ToolResult, marker: str) -> str:
    names, summaries, table = result.facts["names"], result.facts["summaries"], result.facts["table"]
    lead = [f"**{n}** ({s['team']}): {plural(s['goals'], 'goal')} and {plural(s['assists'], 'assist')} in "
            f"{s['minutes']:,} minutes" for n, s in zip(names, summaries, strict=True)]
    parts = [f"{join_words(lead)}, season {summaries[0]['season']}{mark(marker)}."]
    ahead: dict[str, list[str]] = {n: [] for n in names}
    for row in table:
        known = [(c["value"], n) for c, n in zip(row["cells"], names, strict=True) if c]
        if len(known) < len(names) or len({v for v, _ in known}) == 1:
            continue
        best = (max if row["higher_is_better"] else min)(known)[1]
        ahead[best].append(label_in_text(row["metric"]))
    order = sorted(names, key=lambda n: -len(ahead[n]))
    phrases = [f"{n} leads on {join_words(ahead[n][:5])}" + (" among others" if len(ahead[n]) > 5 else "")
               for n in order if ahead[n]]
    if phrases:
        parts.append("; ".join(phrases) + f"{mark(marker)}.")
    head = f"| Per 90 minutes | {' | '.join(names)} |\n| --- |{' ---: |' * len(names)}"
    lines = [f"| xG (season total) | {' | '.join(number(s['xg']) for s in summaries)} |",
             f"| xA (season total) | {' | '.join(number(s['xa']) for s in summaries)} |"]
    for row in table[:10]:
        unit = "%" if row["unit"] == "%" else ""
        cells = [f"{number(c['value'])}{unit}" + (f" ({ordinal(c['percentile'])})" if c["percentile"] is not None else "")
                 if c else "-" for c in row["cells"]]
        lines.append(f"| {row['metric']} | {' | '.join(cells)} |")
    parts.append("\n".join([head, *lines]))
    parts.append(f"In brackets: percentile within the player's own position group{mark(marker)}.")
    if all(s["performance_score"] is not None for s in summaries):
        scores = [f"{n} {number(s['performance_score'], 1)}" for n, s in zip(names, summaries, strict=True)]
        parts.append(f"Performance score out of 100: {join_words(scores)}{mark(marker)}.")
    return "\n\n".join(parts)


def ranking(result: ToolResult, marker: str) -> str:
    f, rows = result.facts, result.rows
    unit = {"total": "", "per 90": " per 90", "%": "%", "0-100": ""}[f["unit"]]
    label = label_in_text(f["label"])

    def value(row: dict[str, Any]) -> str:
        amount = number(row[f["column"]], 1 if f["unit"] == "0-100" else 2)
        if f["unit"] == "0-100":
            return amount
        if unit == "%":
            return f"{amount}%"
        return f"{amount} {singular(label) if row[f['column']] == 1 else label}{unit}"

    first = rows[0]
    order = "had the lowest value" if f["lowest"] else "leads"
    intro = (f"**{first['player']}** ({first['team']}) {order} {'among' if order == 'leads' else 'of'} {f['who']} in {f['scope']} by "
             f"{label}, {f['season']}: {value(first)}{mark(marker)}.")
    lines = [f"{r['rank']}. **{r['player']}** ({r['team']}): {value(r)} in {plural(r['matches'], 'match', 'matches')}" for r in rows]
    return f"{intro}\n\n" + "\n".join(lines)


def similar(result: ToolResult, marker: str) -> str:
    ref = result.facts["ref"]
    lines = []
    for i, r in enumerate(result.rows, start=1):
        shared = f"; shared: {r['shared_traits']}" if r["shared_traits"] else ""
        lines.append(f"{i}. **{r['player']}** ({r['team']}), similarity {number(r['similarity'])}{shared}")
    return (f"These players had the playing profile closest to **{ref.name}** ({ref.team}){mark(marker)}:\n\n"
            + "\n".join(lines) + "\n\nSimilarity describes style and output in one season, not price, age or availability.")


# ------------------------------------------------------------------------------------- teams -----
def _record(r: dict[str, Any]) -> str:
    return f"{plural(r['won'], 'win')}, {plural(r['drawn'], 'draw')} and {plural(r['lost'], 'defeat')}"


def form(result: ToolResult, marker: str) -> str:
    f = result.facts
    r, club, place = f["record"], f["team"], f["place"]
    latest = f["matches"][0].date
    text = (f"**{club.name}** took {r['points']} points from their last {r['played']} league matches: {_record(r)}, "
            f"{r['goals_for']} goals scored and {r['goals_against']} conceded, {number(r['points_per_game'])} points per game "
            f"(up to {day(latest)}){mark(marker)}.")
    if place:
        text += (f" They are {ordinal(place['position'])} of {place['teams']} in {the_league(f['league'])} {f['season']} "
                 f"with {place['points']} points from {plural(place['played'], 'match', 'matches')}{mark(marker)}.")
    lines = [f"- {day(m.date)}: {match_name(m)}" for m in f["matches"][:5]]
    return f"{text}\n\nLatest results:\n" + "\n".join(lines)


def compare_form(result: ToolResult, marker: str) -> str:
    a, b = result.facts["sides"]
    if b["record"]["points_per_game"] > a["record"]["points_per_game"]:
        a, b = b, a
    x, y = a["record"], b["record"]
    gap = x["points_per_game"] - y["points_per_game"]
    names = a["team"].name, b["team"].name
    if gap < EVEN:
        lead = f"There is little between **{names[0]}** and **{names[1]}** on recent results"
    else:
        lead = f"**{names[0]}** have the stronger recent results"
    text = (f"{lead}: {number(x['points_per_game'])} points per game against {number(y['points_per_game'])} for {names[1]} "
            f"over the last {result.facts['last']} league matches{mark(marker)}.")
    lines = [f"- {s['team'].name}: {_record(s['record'])}, goals {s['record']['goals_for']}-{s['record']['goals_against']}"
             + (f", {ordinal(s['position'])} in {the_league(s['league'])} {s['season']}" if s["position"] else "") for s in (a, b)]
    parts = [text, "\n".join(lines)]
    if a["elo"] and b["elo"] and a["league"] == b["league"]:
        higher, lower = (a, b) if a["elo"] >= b["elo"] else (b, a)
        difference = higher["elo"] - lower["elo"]
        if difference < 25:
            verdict = "The Elo rating, which looks at a longer period, puts them almost level"
        elif higher is a or gap < EVEN:
            verdict = f"The Elo rating, which looks at a longer period, favours {higher['team'].name}"
        else:
            verdict = f"The Elo rating, which looks at a longer period, still favours {higher['team'].name}"
        parts.append(f"{verdict}: {number(higher['elo'], 0)} against {number(lower['elo'], 0)}{mark(marker)}.")
    return "\n\n".join(parts)


def team_season(result: ToolResult, marker: str) -> str:
    f = result.facts
    p, club = f["place"], f["team"]
    place = f"{ordinal(p['position'])} of {p['teams']}"
    if f["finished"] and p["position"] == 1:
        lead = f"**{club.name}** won {the_league(f['league'])} {f['season']} with {p['points']} points"
    else:
        lead = f"**{club.name}** {'finished' if f['finished'] else 'are'} {place} in {the_league(f['league'])} {f['season']} with {p['points']} points"
    text = (f"{lead} from {plural(p['played'], 'match', 'matches')}: {_record(p)}, {p['goals_for']} goals scored and "
            f"{p['goals_against']} conceded{mark(marker)}.")
    parts = [text, f"At home they took {f['home']['points']} points ({_record(f['home'])}), away {f['away']['points']} "
                   f"({_record(f['away'])}){mark(marker)}."]
    if "xg_for" in f:
        parts.append(f"Expected goals were {number(f['xg_for'], 1)} for and {number(f['xg_against'], 1)} against{mark(marker)}.")
    if f.get("scorers"):
        parts.append("Leading scorers: " + join_words([f"{s['player']} ({plural(s['goals'], 'goal')}, {plural(s['assists'], 'assist')})"
                                                       for s in f["scorers"]]) + f"{mark(marker)}.")
    return "\n\n".join(parts)


def standings(result: ToolResult, marker: str, *, bottom: bool = False) -> str:
    f = result.facts
    table = f["table"]
    first, second, league = table[0], table[1], f"{the_league(f['league'])} {f['season']}"
    margin = first["points"] - second["points"]
    ahead = f"{plural(margin, 'point')} ahead of {second['team']}" if margin else f"level on points with {second['team']} but with the better goal difference"
    if f["finished"]:
        text = f"**{first['team']}** finished top of {league} with {first['points']} points, {ahead}{mark(marker)}."
    else:
        text = f"**{first['team']}** lead {league} with {first['points']} points, {ahead}{mark(marker)}."
    if bottom:
        last = table[-3:]
        text = (f"The bottom three of {league} {'were' if f['finished'] else 'are'} "
                f"{join_words([t['team'] for t in last])}{mark(marker)}.")
    shown = table[-5:] if bottom else table[:6]
    lines = ["| # | Team | Played | Goals | Points |", "| ---: | --- | ---: | ---: | ---: |"]
    lines += [f"| {t['position']} | {t['team']} | {t['played']} | {t['goals_for']}-{t['goals_against']} | {t['points']} |" for t in shown]
    return f"{text}\n\n" + "\n".join(lines)


def champions(tables: list[tuple[ToolResult, str]], season: str) -> str:
    lines = []
    for result, marker in tables:
        first, second = result.facts["table"][:2]
        verb = "" if result.facts["finished"] else " (leading, season not finished)"
        lines.append(f"- {result.facts['league']}: **{first['team']}**{verb}, {first['points']} points, "
                     f"{first['points'] - second['points']} ahead of {second['team']}{mark(marker)}")
    return f"Top of the league tables in {short_season(season)}:\n\n" + "\n".join(lines)


def team_ranking(result: ToolResult, marker: str) -> str:
    f = result.facts
    measure, ranked = f["measure"], measure_values(result)
    row, value = ranked[0]

    def shown(v: Any) -> str:
        if measure.key == "possession":
            return f"{number(v, 1)}% possession"
        if measure.key == "goal_difference":
            return f"a goal difference of {v:+d}"
        return f"{number(v, 1)} {singular(measure.label) if v == 1 else measure.label}"

    rank = "lowest" if f["lowest"] else "highest"
    text = f"**{row['team']}** had the {rank} figure in {f['where']}: {shown(value)} in {row['played']} matches{mark(marker)}."
    if f["level"] > 1:
        text += f" {plural(f['level'], 'team')} are level on this."
    lines = []
    for r, v in ranked:
        rate = f", {number(r['per_match'])} per match" if "per_match" in r and measure.key != "goal_difference" else ""
        lines.append(f"{r['position']}. **{r['team']}** ({r['league']}): {shown(v)}{rate}")
    return f"{text}\n\n" + "\n".join(lines)


def league_ranking(result: ToolResult, marker: str, *, quality: bool = False) -> str:
    rows, period = result.facts["rows"], result.facts["period"]
    first = rows[0]
    text = f"**{first['league']}** had the most goals, {number(first['goals_per_match'])} goals per match, {period}{mark(marker)}."
    if quality:
        text = ("The data cannot say which league is better: teams from different leagues never meet in it. What it does show is how "
                f"the leagues differ, {period}{mark(marker)}.")
    lines = ["| League | Matches | Goals per match | Home wins | Draws | Away wins |", "| --- | ---: | ---: | ---: | ---: | ---: |"]
    lines += [f"| {r['league']} | {r['matches']:,} | {number(r['goals_per_match'])} | {r['home_win_pct']:.1f}% | {r['draw_pct']:.1f}% | "
              f"{r['away_win_pct']:.1f}% |" for r in rows]
    return f"{text}\n\n" + "\n".join(lines)


def biggest_wins(result: ToolResult, marker: str) -> str:
    f = result.facts
    first, *rest = f["matches"]
    what = {"Highest scoring matches": "is the match with the most goals", "Heaviest defeats": "is the heaviest defeat",
            "Biggest wins": "is the biggest win"}[f["kind"]]
    of = f" of {f['club'].name}" if f["club"] else ""
    text = f"**{match_name(first)}** on {day(first.date)} {what}{of} in {f['where']}{mark(marker)}."
    if rest:
        text += "\n\nNext:\n" + "\n".join(f"- {day(m.date)}: {match_name(m)}" for m in rest)
    return text


def head_to_head(result: ToolResult, marker: str) -> str:
    f = result.facts
    a, b, r = f["a"], f["b"], f["record"]
    first, latest = f["matches"][-1], f["matches"][0]
    if r["won"] == r["lost"]:
        lead = f"**{a.name}** and **{b.name}** are level"
    else:
        ahead, behind = (a, b) if r["won"] > r["lost"] else (b, a)
        lead = f"**{ahead.name}** have the better record against {behind.name}"
    text = (f"{lead}. In {plural(f['total'], 'league meeting')} since {day(first.date)}, {a.name} won {r['won']}, {b.name} won "
            f"{r['lost']} and {r['drawn']} {'was' if r['drawn'] == 1 else 'were'} drawn, with {r['goals_for']} goals for {a.name} and "
            f"{r['goals_against']} for {b.name}{mark(marker)}.")
    lines = [f"- {day(m.date)}: {match_name(m)}" for m in f["matches"][:5]]
    return f"{text}\n\nThe latest {'meeting' if latest is first else 'meetings'}:\n" + "\n".join(lines)


# ----------------------------------------------------------------------------------- matches -----
def match_intro(result: ToolResult, marker: str) -> str:
    f = result.facts
    m = f["match"]
    where = f" at {m.stadium}" if m.stadium else ""
    if m.home_goals == m.away_goals:
        text = f"**{f['home'].name} and {f['away'].name} drew {m.home_goals}-{m.away_goals}**"
    else:
        winner, loser = (f["home"], f["away"]) if m.home_goals > m.away_goals else (f["away"], f["home"])
        text = f"**{winner.name} beat {loser.name} {max(m.home_goals, m.away_goals)}-{min(m.home_goals, m.away_goals)}**"
    half = ""
    if m.home_goals_ht is not None:
        high, low = max(m.home_goals_ht, m.away_goals_ht), min(m.home_goals_ht, m.away_goals_ht)
        leader = f["home"].name if m.home_goals_ht > m.away_goals_ht else f["away"].name
        half = f" At half-time it was {high}-{low}{mark(marker)}." if high == low else f" {leader} led {high}-{low} at half-time{mark(marker)}."
    return f"{text}{where} in {the_league(f['league'])} {f['season']}, on {day(m.date)}{mark(marker)}.{half}"


def match_story(result: ToolResult, marker: str) -> str:
    """Goals, what the statistics say, and whether the score matches the chances."""
    f = result.facts
    m, stats, home, away = f["match"], f["stats"], f["home"].name, f["away"].name
    parts = []
    if f["goals"]:
        parts.append("Goals: " + "; ".join(goal_phrase(g) for g in f["goals"]) + f"{mark(marker)}.")
    if "Expected goals (xG)" in stats:
        hx, ax = stats["Expected goals (xG)"]
        text = f"Expected goals were {number(hx)} for {home} and {number(ax)} for {away}"
        goal_gap, xg_gap = m.home_goals - m.away_goals, hx - ax
        if abs(xg_gap) < 0.3:
            reading = "the chances were even" + ("" if goal_gap == 0 else ", so finishing or goalkeeping decided it")
        elif goal_gap == 0:
            reading = f"{home if xg_gap > 0 else away} had the better chances and could have won"
        elif (goal_gap > 0) == (xg_gap > 0):
            reading = "the winner also had the better chances"
        else:
            reading = f"{home if xg_gap > 0 else away} had the better chances but lost"
        parts.append(f"{text}: {reading}{mark(marker)}.")
        detail = [f"shots {stats['Shots'][0]}-{stats['Shots'][1]}"] if "Shots" in stats else []
        if "Shots on target" in stats:
            detail.append(f"on target {stats['Shots on target'][0]}-{stats['Shots on target'][1]}")
        if "Possession %" in stats:
            detail.append(f"possession {stats['Possession %'][0]}%-{stats['Possession %'][1]}%")
        if detail:
            parts.append(f"{home} against {away}: {', '.join(detail)}{mark(marker)}.")
    return "\n\n".join(parts)


def best_player(result: ToolResult, marker: str) -> str:
    """One sentence about the top-rated player."""
    p = result.facts["players"][0]
    why = reasons(p)
    return (f"**{p['name']}** ({p['team']}) had the highest rating, {number(float(p['rating']), 1)} out of 10"
            f"{': ' + why if why else ''}{mark(marker)}.")


def best_players(result: ToolResult, marker: str, skip: int = 0) -> str:
    lines = []
    for i, p in enumerate(result.facts["players"], start=1):
        if i <= skip:
            continue
        why = reasons(p)
        lines.append(f"{i}. **{p['name']}** ({p['team']}), {number(float(p['rating']), 1)}{': ' + why if why else ''}")
    return f"Highest ratings, 0 to 10{mark(marker)}:\n\n" + "\n".join(lines)


# ------------------------------------------------------------------------------- predictions -----
def prediction(forecast: ToolResult, why: ToolResult | None, markers: tuple[str, str | None]) -> str:
    f = forecast.facts
    home, away, p = f["home"].name, f["away"].name, f["percent"]
    top = max(p, key=lambda k: p[k])
    lead = {"home": f"**{home}** are the more likely winners", "away": f"**{away}** are the more likely winners",
            "draw": "A **draw** is the most likely single outcome"}[top]
    m1 = mark(markers[0])
    parts = [f"{lead} with {home} at home: {home} win {number(p['home'], 1)}%, draw {number(p['draw'], 1)}%, "
             f"{away} win {number(p['away'], 1)}%{m1}."]
    if f["scorelines"]:
        likely = join_words([f"{s['score']} ({number(s['probability_pct'], 1)}%)" for s in f["scorelines"][:3]])
        parts.append(f"Expected goals are {number(f['goals'][0])} for {home} and {number(f['goals'][1])} for {away}. "
                     f"Most likely scores: {likely}{m1}.")
    if why and markers[1]:
        # the first sentence repeats the probabilities given above
        lines = [f"- {line.rstrip('.').replace('This lowers it', 'This lowers that chance')}." for line in why.facts["narrative"][1:6]]
        if lines:
            parts.append(f"What drives it{mark(markers[1])}:\n" + "\n".join(lines))
    level = f["confidence"]["level"]
    parts.append(f"Confidence is {level}{m1}. {f['confidence']['note']}")
    return "\n\n".join(parts)


def quality(result: ToolResult, marker: str) -> str:
    versions = {v["name"]: v for v in result.facts["versions"]}
    parts = []
    outcome = versions.get("match_outcome")
    if outcome:
        m = outcome["metrics"]
        text = "The match outcome model"
        if m.get("accuracy") is not None:
            text += f" named the right result in {number(100 * float(m['accuracy']), 1)}% of test matches"
        if m.get("log_loss") is not None:
            text += f"{' with' if m.get('accuracy') is not None else ' has'} a log loss of {number(float(m['log_loss']), 3)} (lower is better)"
        parts.append(f"{text}{mark(marker)}. Three outcomes are possible, so this is better than chance but often wrong.")
        base = [f"{b.get('name')}: log loss {number(float(b['log_loss']), 3)}" for b in result.facts["baselines"] if b.get("log_loss") is not None]
        if base:
            text = f"For comparison, simple baselines{mark(marker)}: {'; '.join(base)}."
            closest = min(float(b["log_loss"]) for b in result.facts["baselines"] if b.get("log_loss") is not None)
            if m.get("log_loss") is not None and float(m["log_loss"]) > closest - 0.005:
                text += " The model is no more than marginally better than the best of them."
            parts.append(text)
    seen: dict[str, list[str]] = {}
    for row in result.rows:
        if not row["algorithm"].startswith("baseline") and row["model"] != "match outcome":
            measure = row["measure"] if row["measure"][1:2].isupper() else f"{row['measure'][0].lower()}{row['measure'][1:]}"
            seen.setdefault(row["model"], []).append(f"{measure} {number(row['value'], 3)}")
    if seen:
        parts.append(f"Other models{mark(marker)}:\n" + "\n".join(f"- {MODEL_NAMES.get(name, name.capitalize())}: {', '.join(v[:3])}" for name, v in seen.items()))
    return "\n\n".join(parts)


def coverage(result: ToolResult, marker: str) -> str:
    f = result.facts
    lines = [f"- {r['league']}: {r['first_season']} to {r['last_season']}, {r['matches']:,} matches" for r in f["rows"]]
    return (f"The database holds {f['total']:,} league matches, {f['events']:,} of them with full event data, and "
            f"{f['players']:,} player seasons{mark(marker)}.\n\n" + "\n".join(lines))
