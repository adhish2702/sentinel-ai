# Datasets

Two public sources feed SENTINEL AI. No statistic, player attribute or market value is invented: what the sources do not
contain is shown as missing.

## 1. openfootball/football.json: match results

| | |
| --- | --- |
| Source | <https://github.com/openfootball/football.json> |
| Licence | Public domain (CC0 1.0). No restrictions |
| Content used | Date, teams, half-time and full-time score |
| Coverage | 25,712 matches: England and Germany from 2010/11, Spain from 2012/13, Italy from 2013/14, France from 2014/15, all to 2026-09-20 |
| Stored | `data/raw/openfootball/<season>/<division>.json` |

Known gaps in the source: Serie A 2024/25 has 370 of 380 matches, Ligue 1 2025/26 has 305 of 306, and Ligue 1 2019/20 was
abandoned after 279. Five awarded results are included as published.

## 2. StatsBomb Open Data: event data

| | |
| --- | --- |
| Source | <https://github.com/statsbomb/open-data> |
| Licence | [StatsBomb Public Data User Agreement](https://raw.githubusercontent.com/statsbomb/open-data/master/LICENSE.pdf) |
| Content used | Every on-ball event, lineups and shot freeze frames for 1,517 matches of 2015/16 |
| Coverage | Premier League 380, La Liga 380, Serie A 380, Ligue 1 377 of 380 |
| Stored | `<runtime dir>/data/raw/statsbomb/` (gzip JSON, outside the repository) |

**Restrictions you must respect**

- Research and analysis only. The agreement forbids commercial exploitation of the data *or of analysis derived from it*.
- The data must not be redistributed: do not commit it, bake it into an image, or push it to a public DVC remote.
- Published analysis must credit StatsBomb with its brand logo (available in their media pack). The app shows a text credit;
  add the official logo before publishing screenshots or a public deployment.
- StatsBomb asks users to register at <https://statsbomb.com/resource-centre>.

A commercial version of this product therefore needs a commercial event-data licence.

**Bundesliga is excluded** from event analytics because only 34 of its 306 matches from 2015/16 are published.
Because 3 Ligue 1 matches are missing, some totals are slightly below the official record (Zlatan Ibrahimović has 36 goals
here and 38 officially).

## Sources considered and rejected

- **football-data.co.uk** has shots, cards and betting odds, but its terms limit use to private individuals and exclude
  "data training products using automated bots". It was replaced during development and none of it remains in the project.
- **Kaggle and scraped FBref, Transfermarkt or Understat sets**: unclear or restrictive upstream rights.

## Pipeline

```
download.py  ->  results.py / events.py  ->  ingest.py  ->  PostgreSQL  ->  data/processed/*.parquet
raw files        validate, clean, derive     link, upsert     source of truth   versioned training input
```

| Step | What happens |
| --- | --- |
| Download | Resumable, retried, atomic writes. `data/raw/manifest.json` stores a SHA-256 per file |
| Validate | Required columns, dates, scores, known divisions. Bad rows are dropped and counted, never guessed |
| Clean | Club names unified across seasons (`team_names.py`), duplicate fixtures removed, impossible shot counts set to missing |
| Link | StatsBomb teams are matched to result teams by voting on identical dates and scores, not by name |
| Cross-check | The two sources agree on the score of all 1,517 shared matches |
| Export | Parquet snapshots with a content hash, `data_version`, stored with every trained model |

Definitions of derived statistics (progressive passes, PPDA, possession, minutes) are in
[ml_engine/data/events.py](../ml_engine/data/events.py). Possession is the share of time between the first and last event of
each possession chain, so it can differ from broadcast figures.

## Adding your own results

Administrators can upload a CSV on the Datasets page. Required columns: `Div, Date, HomeTeam, AwayTeam, FTHG, FTAG, FTR`
(`Div` is one of `E0, SP1, I1, D1, F1`). Optional: `HTHG, HTAG, HS, AS, HST, AST, HC, AC, HF, AF, HY, AY, HR, AR, Referee`.
Only upload data you have the right to use.

## If a source is unavailable

Place files in the paths above and run `python -m ml_engine.data.ingest`; the downloader is not needed.
