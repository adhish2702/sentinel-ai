# Integration contracts

Owned by the Principal Architect. Code wins over prose: the API contract is
[backend/schemas/api.py](../backend/schemas/api.py), the relational contract is
[shared/db/models.py](../shared/db/models.py). This file fixes ownership and the Python interfaces between packages.

## Dependency direction

`shared` <- `ml_engine`, `recommendation_engine`, `deep_learning`, `computer_vision`, `nlp_engine` <- `mlops` <- `backend` <- `frontend` (HTTP only).

- Engines never import `backend` or `mlops`. `nlp_engine` may import `ml_engine` and `recommendation_engine` public functions.
- `backend` imports engine functions lazily (inside the service function) so that the API starts without torch.
- Models load through `shared.registry.load_active(name)`; a missing model raises `ModelNotTrained` -> HTTP 503.
- Runs are logged with `shared.tracking.tracked_run(...)`.

## Ownership (one writer per path)

| Path | Owner |
| --- | --- |
| `shared/`, `backend/schemas/api.py`, `ml_engine/data/`, `migrations/`, `pyproject.toml`, `requirements*.txt`, `.env*`, `docs/INTEGRATION_CONTRACTS.md`, `docs/ARCHITECTURE.md`, `PROJECT_*.md`, `README.md` | Architect |
| `ml_engine/` (except `data/`), `recommendation_engine/`, `tests/unit/ml/` | ML engineer |
| `deep_learning/`, `computer_vision/`, `tests/unit/dl/`, `tests/unit/cv/` | DL + CV engineer |
| `nlp_engine/`, `tests/unit/nlp/` | GenAI engineer |
| `backend/` (except `schemas/api.py`), `tests/integration/` | Backend engineer |
| `frontend/` | Frontend engineer |
| `mlops/`, `docker/`, `docker-compose.yml`, `.github/`, `dvc.yaml`, `.dvc/`, `params.yaml`, `scripts/`, `tests/unit/mlops/` | MLOps engineer |

Need a change in a file you do not own? Say so in your report; do not edit it.

## Data available to every engine

`data/processed/*.parquet`, exported from PostgreSQL by `ml_engine.data.ingest` (ids equal database ids):

| File | Rows | Notes |
| --- | --- | --- |
| `matches.parquet` | 25,712 | 5 leagues, 2010/11 to 2026-09-20. Shots, corners, fouls, cards, xG and possession only for the 1,517 event matches |
| `shots.parquet` | 37,888 | 2015/16, four leagues, with freeze-frame context |
| `player_match_stats.parquet` | 42,096 | one row per player appearance |
| `player_season_stats.parquet` | 2,214 | `id` is the "player id" of the API; `touch_grid` is a JSON string, 12 x 8 |

`metadata.json` holds `data_version`. Coordinates are 120 x 80, always attacking towards x = 120.
Event data has no Bundesliga (the open release is incomplete) and 377 of 380 Ligue 1 matches.

## Python interfaces

```python
# ml_engine/metrics_catalogue.py: single source for metric keys, labels, groups, units (see api.MetricInfo)
METRICS: list[Metric]                             # .key .label .group .unit .higher_is_better .description
def metric_frame(season_stats: DataFrame) -> DataFrame   # adds per-90 and percentage columns, indexed by id

# ml_engine/prediction/match.py
def predict_match(home_team_id, away_team_id, competition_id=None) -> dict
    # probabilities, expected_home_goals, expected_away_goals, likely_scorelines, models, confidence,
    # key_features, features (raw model inputs), model_version, data_through, warnings
def explain_match(home_team_id, away_team_id, competition_id=None) -> dict        # api.PredictionExplanation
def refresh_state() -> None                       # drop cached team state after new results are ingested

# ml_engine/prediction/xg.py
def model_xg(shots: DataFrame) -> ndarray
# ml_engine/prediction/rating.py
def match_ratings(player_match_stats: DataFrame) -> Series      # 0-10, transparent weighted formula
# ml_engine/feature_engineering/elo.py
def elo_history(team_id: int) -> list[dict]       # {date, elo}, after each match
# ml_engine/explainability/global_importance.py
def explainable_models() -> list[str];  def global_explanation(name) -> dict      # api.GlobalExplanation
# ml_engine/evaluation/monitoring.py
def monthly_performance(months=24) -> list[dict]  # api.PerformancePoint: walk-forward on the untouched test period

# recommendation_engine/__init__.py  (ids are player_season_stats.id)
def similar_players(player_id, k=10, competition_ids=None, min_minutes=900) -> list[dict]  # {id, similarity, shared_traits, differences}
def rank_players(weights, filters, limit) -> list[dict]     # {id, rank, score, contributions}
def hidden_value_players(position_group=None, competition_id=None, limit=25) -> list[dict]
def explain_score(player_id) -> dict              # components, narrative, strengths, weaknesses, metric_values
def cluster_map() -> dict                         # api.ClusterMap with example ids

# deep_learning
from deep_learning.lstm.predict import sequence_probabilities       # (home_id, away_id) -> {home, draw, away}
from deep_learning.cnn.predict import role_probabilities            # (touch_grids: ndarray[n,12,8]) -> list[dict]
from deep_learning.autoencoders.detect import score_player_matches  # (frame) -> DataFrame[score, drivers]

# computer_vision/pipeline.py
@dataclass class VideoOptions: max_frames, frame_stride, confidence, model, device
def analyse_video(source: Path, out_dir: Path, options, on_progress: Callable[[float, str], None],
                  should_cancel: Callable[[], bool]) -> dict      # VideoResult: JSON-serialisable
def probe_video(path) -> dict                     # {width,height,fps,frames,duration_seconds}; ValueError if unreadable

# nlp_engine
from nlp_engine.chatbot.analyst import answer     # (question, history) -> dict (api.ChatMessageOut fields: content, sources, provider, is_fallback, suggestions)
from nlp_engine.chatbot.reports import scouting_report, match_summary   # (id) -> dict (api.ScoutingReport)
from nlp_engine.retrieval.index import build_index, index_status, search
from nlp_engine.providers import get_provider     # .name .model .is_fallback .message

# mlops
python -m mlops.train --pipeline all|match_outcome|xg|players|anomaly|deep     # used by the CLI, DVC and the job worker
from mlops.train import run_pipeline              # (name, on_progress) -> dict
from mlops.drift import run_drift_report, latest_drift_report
from mlops.experiments import list_runs
```

Training entry points that `mlops.train` calls, each returning the registered model ids:
`ml_engine.training.match_outcome.train()`, `ml_engine.training.xg.train()`, `recommendation_engine.training.train()`
(writes `player_profiles`), `ml_engine.anomaly.detect.run()` (writes `anomalies`), `deep_learning.lstm.train.train()`,
`deep_learning.cnn.train.train()`, `deep_learning.autoencoders.train.train()`.

Registry names: `match_outcome`, `xg`, `player_clusters`, `player_anomaly`, `match_anomaly`, `form_sequence`, `role_cnn`, `player_autoencoder`.

## HTTP routes (prefix `/api/v1`, bearer JWT unless marked public)

| Route | Response |
| --- | --- |
| `GET /health` (public), `GET /public/overview` (public) | `{status}`, `DashboardSummary` |
| `POST /auth/register`, `POST /auth/login` (public), `GET\|PATCH /auth/me`, `POST /auth/change-password` | `TokenOut`, `UserOut` |
| `POST /auth/forgot-password` (`PasswordForgotten`), `POST /auth/reset-password` (`PasswordReset`), both public | `ResetLinkOut`, `TokenOut` |
| `GET /meta/filters` | `FiltersOut` |
| `GET /dashboard/summary?competition_id&season` | `DashboardSummary` |
| `GET /dashboard/league-comparison?season`, `GET /dashboard/trends?competition_id` | `LeagueComparisonRow[]`, `TrendPoint[]` |
| `GET /dashboard/top-players?metric&competition_id&position_group&limit`, `GET /dashboard/recent-matches?competition_id&season&limit` | `PlayerRow[]`, `MatchRow[]` |
| `GET /standings?competition_id&season` | `StandingRow[]` |
| `GET /teams?competition_id&season&search`, `GET /teams/{id}?season` | `TeamRef[]`, `TeamDetail` |
| `GET /matches?competition_id&season&team_id&has_events&page&page_size`, `GET /matches/{id}` | `Page<MatchRow>`, `MatchDetail` |
| `POST /matches/{id}/summary` | `ScoutingReport` |
| `POST /predictions`, `POST /predictions/explain` (`PredictionIn`), `GET /predictions/models` | `MatchPredictionOut`, `PredictionExplanation`, `ModelComparison` |
| `GET /players?search&competition_id&team_id&position_group&cluster&min_minutes&sort&order&metrics&page&page_size` | `Page<PlayerRow>` |
| `GET /players/clusters`, `GET /players/hidden-value?position_group&competition_id&limit`, `GET /players/compare?ids=1,2` | `ClusterMap`, `HiddenValuePlayer[]`, `PlayerDetail[]` |
| `POST /players/rank` (`RankIn`) | `RankedPlayer[]` |
| `GET /players/{id}`, `GET /players/{id}/similar?k&competition_id`, `POST /players/{id}/report` | `PlayerDetail`, `SimilarPlayer[]`, `ScoutingReport` |
| `POST /videos` (multipart `file`), `POST /videos/sample`, `GET /videos`, `GET /videos/{job_id}`, `POST /videos/{job_id}/cancel`, `DELETE /videos/{job_id}` | `VideoAnalysisOut` |
| `GET /media/{token}` (public, signed and expiring, supports Range) | video or image bytes |
| `GET /analyst/status`, `GET\|POST /analyst/sessions`, `GET\|DELETE /analyst/sessions/{id}`, `POST /analyst/sessions/{id}/messages` | `AnalystStatus`, `ChatSessionOut`, `ChatSessionDetail`, `ChatMessageOut` |
| `GET /explain/models`, `GET /explain/models/{name}` | `[{name,label}]`, `GlobalExplanation` |
| `GET /anomalies?entity_kind&method&direction&page&page_size` | `AnomalyPage` |
| `GET /models`, `POST /models/{id}/activate` (admin), `POST /models/train` (admin, `TrainIn`), `GET /experiments` | `ModelVersionOut[]`, `ModelVersionOut`, `JobOut`, `ExperimentRun[]` |
| `GET /monitoring`, `POST /monitoring/drift` (admin) | `MonitoringOut`, `JobOut` |
| `GET /datasets`, `POST /datasets` (admin, multipart `file`), `GET /datasets/{id}`, `POST /datasets/{id}/ingest` (admin), `DELETE /datasets/{id}` (admin, uploads only) | `DatasetOut` |
| `GET /system/status`, `GET /jobs?kind`, `GET /jobs/{id}`, `GET /jobs/{id}/logs` | `SystemStatus`, `JobOut`, `JobLogOut[]` |
| `GET /users`, `PATCH /users/{id}` (admin) | `UserOut` |

Errors are always `{"detail": string}` (validation errors: FastAPI's default 422 list). 401 unauthenticated, 403 forbidden,
404 unknown id, 409 conflict, 413 too large, 415 wrong type, 503 model not trained.

## `VideoResult` (stored in `jobs.result`)

```jsonc
{
  "video": {"width": 1280, "height": 720, "fps": 25.0, "frames": 750, "duration_seconds": 30.0},
  "processing": {"model": "yolo11n.pt", "device": "cuda:0", "tracker": "bytetrack", "frames_processed": 375, "frame_stride": 2, "seconds": 21.4, "fps": 17.5},
  "files": {"annotated": "annotated.mp4", "thumbnail": "thumbnail.jpg"},
  "summary": {"tracks": 24, "mean_players_per_frame": 14.2, "ball_detected_pct": 31.0},
  "teams": [{"id": 0, "color": "#d23b3b", "tracks": 11}],
  "tracks": [{"id": 7, "team": 0, "frames": 312, "first_seconds": 0.0, "last_seconds": 29.8, "mean_confidence": 0.71,
              "distance": 412.0, "path": [[t, x, y]], "heatmap": [[12 x 8 floats]]}],
  "ball_path": [[t, x, y]],
  "team_heatmaps": {"0": [[12 x 8 floats]]},
  "coordinates": {"space": "pitch" , "units": "metres", "note": "..."},   // or "image" / "normalised frame units"
  "detections_timeline": [{"t": 0.0, "players": 14, "ball": true}],
  "limitations": ["Track ids are anonymous and are not player identities.", "..."]
}
```
