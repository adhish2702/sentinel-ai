# Sentinel AI

Football analytics, match prediction and scouting. It runs on real public data: 25,712 league results since 2010 and every
on-ball event of 1,517 matches from 2015/16.

![Overview with match outcomes, model accuracy and findings](docs/screenshots/dashboard.png)

## What it does

| Area | Function |
| --- | --- |
| Matches | League overview, tables, team pages, shot maps and expected goals |
| Prediction | Win, draw and loss probabilities from five models and an LSTM, with the reasons (SHAP and LIME) |
| Players | Search, comparison of up to five players, playing styles, similar players |
| Scouting | Ranking with your own weights, players whose output is high for their exposure |
| AI analyst | Answers questions from the database and cites the source of every figure |
| Video | Finds and follows players and the ball, separates the teams by kit colour, measures movement |
| Outliers | Performances and matches that differ most from what is typical |
| Models and data | Training, versions, drift checks, dataset upload |

![Win, draw and loss probabilities for Arsenal against Chelsea](docs/screenshots/prediction.png)

![Players followed in a match clip](docs/screenshots/video.png)

*Clip: "Dunaszerdahely-Zsolna (4)" by Elekes Andor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), via Wikimedia
Commons. Trimmed, re-encoded and annotated.*

## How good are the models?

Scores are for matches, shots and players that the model never saw. Lower log loss is better.

| Model | Score | Yardstick |
| --- | --- | --- |
| Match result (logistic regression) | log loss 0.989, right result 52% | Elo ratings alone: 0.989 |
| Match result (LSTM on recent form) | log loss 0.989, right result 52% | Elo ratings alone: 0.989 |
| Expected goals (LightGBM) | log loss 0.243, ROC AUC 0.818 | StatsBomb's own model: 0.240 and 0.823 |
| Playing position (CNN on touch maps) | right in 88% of cases | Logistic regression: 88% |

The match models do not beat Elo ratings, and the CNN does not beat a simple model. Details are in
[docs/MODEL_DOCUMENTATION.md](docs/MODEL_DOCUMENTATION.md).

## Start

You need Python 3.12 or newer, Node.js 22 and PostgreSQL 17. An NVIDIA GPU is optional; video analysis and deep learning use it.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1     # Windows
```
```bash
scripts/setup.sh                                               # Linux, macOS
```

Setup writes `.env` with generated secrets, including the administrator login. Then, with the Python of the new environment:

```bash
python scripts/dev.py db init            # a separate PostgreSQL cluster on port 5433
python -m alembic upgrade head
python -m ml_engine.data.download        # public data, can be resumed
python -m ml_engine.data.ingest
python -m mlops.train --pipeline all
python scripts/dev.py up                 # API, worker and frontend
```

Open <http://localhost:5173>. The API describes itself at <http://localhost:8000/docs>.

To use it on a phone, start it with `python scripts/dev.py up --lan` and open <http://localhost:5173/phone>. There is an Android app
and a home-screen version for the iPhone: [docs/MOBILE.md](docs/MOBILE.md).

The analyst works without a language model. To use one, set `SENTINEL_ANTHROPIC_API_KEY`, or an OpenAI-compatible server, in `.env`.

## Documentation

| Document | Content |
| --- | --- |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | What works, what was not tested, known limits |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Parts, decisions, security |
| [docs/MODEL_DOCUMENTATION.md](docs/MODEL_DOCUMENTATION.md) | Every model with its data, scores and limits |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Endpoints and how to call them |
| [docs/DATASETS.md](docs/DATASETS.md) | Sources and licences |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Local, Docker Compose, AWS |
| [docs/MOBILE.md](docs/MOBILE.md) | Android app and iPhone home screen |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), [docs/TESTING.md](docs/TESTING.md) | Working on the code |

Built with FastAPI, PostgreSQL, scikit-learn, XGBoost, LightGBM, PyTorch, YOLO, FAISS, MLflow, React and TypeScript.

## Data and licences

Results come from [openfootball](https://github.com/openfootball/football.json) (public domain). Event data comes from
[StatsBomb Open Data](https://github.com/statsbomb/open-data): **research only, no commercial use, no redistribution**. That also
covers analysis derived from it, such as the player pages and the expected goals model. Read [docs/DATASETS.md](docs/DATASETS.md)
before you publish anything.

Predictions are statistical estimates, not betting advice.
