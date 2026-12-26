"""API contract. The frontend types mirror these models (see frontend/src/types/api.ts).

Change a field here only together with the frontend, and note it in docs/INTEGRATION_CONTRACTS.md.
"player id" in every players endpoint means ``player_season_stats.id`` (a player in one league season).
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")
PositionGroup = Literal["GK", "DF", "MF", "FW"]


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class Page[T](ApiModel):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------------------------- auth -------
class RegisterIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class UserOut(ApiModel):
    id: int
    email: str
    display_name: str
    role: Literal["admin", "analyst"]
    is_active: bool
    preferences: dict[str, Any]
    created_at: dt.datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    user: UserOut


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    preferences: dict[str, Any] | None = None  # default_competition_id, default_season, reduced_motion...


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=128)


class PasswordForgotten(BaseModel):
    email: EmailStr


class AndroidAppOut(BaseModel):
    size_bytes: int
    built_at: dt.datetime


class PhoneAccessOut(BaseModel):
    address: str | None  # null: only this computer can open the server
    android_app: AndroidAppOut | None  # null: scripts/build_app.py has not run


class ResetLinkOut(BaseModel):
    """The same for every address, so that nobody learns which ones have an account."""

    sends_email: bool  # false: no mail server is set up, the link is saved on the server's computer
    valid_minutes: int


class PasswordReset(BaseModel):
    token: str = Field(max_length=1024)
    new_password: str = Field(min_length=10, max_length=128)


class UserAdminUpdate(BaseModel):
    role: Literal["admin", "analyst"] | None = None
    is_active: bool | None = None


# ------------------------------------------------------------------------------ reference -------
class CompetitionOut(ApiModel):
    id: int
    code: str
    name: str
    country: str
    has_event_data: bool


class TeamRef(ApiModel):
    id: int
    name: str
    country: str


class MetricInfo(BaseModel):
    key: str
    label: str
    group: str  # Attacking | Creation | Progression | Possession | Defending | Goalkeeping
    unit: str  # per90 | percent | total
    higher_is_better: bool = True
    description: str


class FiltersOut(BaseModel):
    competitions: list[CompetitionOut]
    seasons: list[str]  # newest first
    event_seasons: list[str]  # seasons with player/event data
    position_groups: list[PositionGroup]
    metrics: list[MetricInfo]
    data_through: dt.date


# ------------------------------------------------------------------------------ dashboard -------
class DashboardSummary(BaseModel):
    matches: int
    teams: int
    players: int  # players with event data in scope
    goals: int
    goals_per_match: float
    home_win_pct: float
    draw_pct: float
    away_win_pct: float
    both_scored_pct: float
    over_2_5_pct: float
    shots_per_match: float | None  # these three are null when the scope has no event data
    cards_per_match: float | None
    xg_per_match: float | None
    event_matches: int
    data_through: dt.date | None


class LeagueComparisonRow(BaseModel):
    competition: CompetitionOut
    matches: int
    goals_per_match: float
    shots_per_match: float | None
    shot_conversion_pct: float | None
    home_win_pct: float
    draw_pct: float
    away_win_pct: float
    both_scored_pct: float
    over_2_5_pct: float
    cards_per_match: float | None
    corners_per_match: float | None
    xg_per_match: float | None


class TrendPoint(BaseModel):
    season: str
    competition_id: int
    competition: str
    matches: int
    goals_per_match: float
    home_win_pct: float
    draw_pct: float
    away_win_pct: float
    both_scored_pct: float
    over_2_5_pct: float


class StandingRow(BaseModel):
    position: int
    team: TeamRef
    played: int
    won: int
    drawn: int
    lost: int
    goals_for: int
    goals_against: int
    goal_difference: int
    points: int  # computed from results: official deductions are not modelled
    form: list[Literal["W", "D", "L"]]  # last five, oldest first


# --------------------------------------------------------------------------------- matches ------
class MatchRow(ApiModel):
    id: int
    date: dt.date
    season: str
    competition: CompetitionOut
    home_team: TeamRef
    away_team: TeamRef
    home_goals: int
    away_goals: int
    result: Literal["H", "D", "A"]
    home_xg: float | None
    away_xg: float | None
    has_events: bool


class ShotOut(ApiModel):
    id: UUID
    team_id: int
    player_id: int  # players.id (person), not a season id
    player_name: str
    minute: int
    second: int
    period: int
    x: float
    y: float
    xg: float
    model_xg: float | None = None  # our own xG model, when active
    outcome: str
    is_goal: bool
    body_part: str
    shot_type: str
    play_pattern: str


class TeamMatchStats(BaseModel):
    team: TeamRef
    goals: int
    shots: int | None
    shots_on_target: int | None
    corners: int | None
    fouls: int | None
    yellows: int | None
    reds: int | None
    xg: float | None
    possession: float | None
    passes: int | None
    pass_accuracy: float | None
    pressures: int | None
    ppda: float | None
    formation: str | None
    pass_network: dict[str, Any] | None  # {nodes:[{player_id,name,x,y,passes}],edges:[{source,target,count}]}
    touch_grid: list[list[float]] | None  # 12 x 8


class PlayerMatchRow(BaseModel):
    player_season_id: int | None  # link target for the player page
    player_id: int
    name: str
    team_id: int
    position: str
    started: bool
    minutes: float
    rating: float | None  # 0-10 transparent match rating, see docs/MODEL_DOCUMENTATION.md
    goals: int
    assists: int
    shots: int
    xg: float
    xa: float
    key_passes: int
    passes: int
    passes_completed: int
    progressive_passes: int
    dribbles_completed: int
    tackles_won: int
    interceptions: int
    pressures: int
    touches: int


class MatchDetail(MatchRow):
    referee: str | None
    stadium: str | None
    home: TeamMatchStats
    away: TeamMatchStats
    shots: list[ShotOut]
    players: list[PlayerMatchRow]


# ---------------------------------------------------------------------------------- teams -------
class EloPoint(BaseModel):
    date: dt.date
    elo: float


class TeamDetail(BaseModel):
    team: TeamRef
    season: str
    seasons: list[str]
    competition: CompetitionOut
    standing: StandingRow
    home_record: dict[str, float]  # played won drawn lost goals_for goals_against
    away_record: dict[str, float]
    averages: dict[str, float | None]  # shots, shots_on_target, corners, fouls, xg, xg_against, possession
    elo_history: list[EloPoint]
    recent_matches: list[MatchRow]
    top_players: list[PlayerRow]


# ----------------------------------------------------------------------------- predictions ------
class PredictionIn(BaseModel):
    home_team_id: int
    away_team_id: int
    competition_id: int | None = None  # default: the home team's latest league


class OutcomeProbabilities(BaseModel):
    home: float
    draw: float
    away: float


class ModelProbabilities(OutcomeProbabilities):
    algorithm: str
    label: str
    is_active: bool


class Scoreline(BaseModel):
    home: int
    away: int
    probability: float


class PredictionConfidence(BaseModel):
    level: Literal["low", "moderate", "high"]
    margin: float  # top minus second probability
    note: str


class MatchPredictionOut(BaseModel):
    home_team: TeamRef
    away_team: TeamRef
    competition: CompetitionOut
    probabilities: OutcomeProbabilities
    expected_home_goals: float
    expected_away_goals: float
    likely_scorelines: list[Scoreline]
    models: list[ModelProbabilities]  # every trained algorithm on the same fixture
    confidence: PredictionConfidence
    key_features: dict[str, float]  # human-meaningful inputs: elo, form points, rolling goals...
    form: dict[Literal["home", "away"], list[MatchRow]]
    head_to_head: list[MatchRow]
    model_version: str
    data_through: dt.date
    warnings: list[str]  # e.g. "Leeds last played in this league in 2023"
    disclaimer: str


class Contribution(BaseModel):
    feature: str
    label: str
    value: float | None
    contribution: float  # signed, towards the explained class


class PredictionExplanation(BaseModel):
    explained_class: Literal["home", "draw", "away"]
    output_space: str  # e.g. "log-odds"
    base_value: float
    shap: list[Contribution]  # by absolute size
    lime: list[Contribution]
    agreement: float | None  # rank agreement between SHAP and LIME top features, 0-1
    narrative: list[str]
    limitations: list[str]
    model_version: str


class ModelMetrics(BaseModel):
    algorithm: str
    label: str
    is_active: bool
    log_loss: float
    brier: float
    accuracy: float
    f1_macro: float
    precision_macro: float
    recall_macro: float
    roc_auc_ovr: float
    ece: float  # expected calibration error
    cv_log_loss: float | None
    fit_seconds: float | None
    per_class: dict[str, dict[str, float]]
    confusion_matrix: list[list[int]]  # rows = actual H,D,A; columns = predicted
    calibration: list[dict[str, Any]]  # [{class, points:[{predicted, observed, count}]}]


class ModelComparison(BaseModel):
    version: str
    trained_at: dt.datetime
    train_period: str
    validation_period: str
    test_period: str
    train_rows: int
    test_rows: int
    models: list[ModelMetrics]
    baselines: list[dict[str, Any]]  # [{name, log_loss, accuracy, brier}]: class prior, Elo-only
    notes: list[str]


# ---------------------------------------------------------------------------------- players ------
class PlayerRow(BaseModel):
    id: int  # player_season_stats.id
    player_id: int
    name: str
    full_name: str
    country: str | None
    position: str
    position_group: PositionGroup
    team: TeamRef
    competition: CompetitionOut
    season: str
    matches: int
    starts: int
    minutes: float
    goals: int
    assists: int
    xg: float
    xa: float
    performance_score: float | None  # null below the minutes threshold
    cluster_label: str | None
    metrics: dict[str, float | None] = {}  # requested extra metrics


class MetricValue(BaseModel):
    key: str
    label: str
    group: str
    unit: str
    value: float | None
    percentile: float | None  # within position group


class PlayerMatchLog(BaseModel):
    match_id: int
    date: dt.date
    opponent: TeamRef
    is_home: bool
    result: Literal["W", "D", "L"]
    minutes: float
    rating: float | None
    goals: int
    assists: int
    xg: float
    xa: float


class SimilarPlayer(BaseModel):
    player: PlayerRow
    similarity: float  # 0-1 cosine
    shared_traits: list[str]
    differences: list[str]


class PlayerDetail(PlayerRow):
    metric_values: list[MetricValue]
    score_components: list[dict[str, Any]]  # [{key,label,score,weight,contribution}]
    score_explanation: list[str]
    role_probabilities: dict[str, float] | None
    hidden_value_index: float | None
    hidden_value_reasons: list[str]
    touch_grid: list[list[float]] | None
    shots: list[ShotOut]
    match_log: list[PlayerMatchLog]
    strengths: list[str]
    weaknesses: list[str]


class ClusterInfo(BaseModel):
    id: int
    label: str
    position_group: PositionGroup
    description: str
    size: int
    defining_traits: list[dict[str, Any]]  # [{metric,label,z}]
    examples: list[PlayerRow]


class ClusterPoint(BaseModel):
    id: int
    name: str
    team: str
    position_group: PositionGroup
    cluster_id: int
    x: float
    y: float
    performance_score: float


class ClusterMap(BaseModel):
    clusters: list[ClusterInfo]
    points: list[ClusterPoint]
    explained_variance: list[float]
    silhouette: float | None
    model_version: str


class RankFilters(BaseModel):
    position_groups: list[PositionGroup] = []
    competition_ids: list[int] = []
    min_minutes: int = Field(default=900, ge=0, le=4000)
    max_minutes: int | None = None
    cluster_labels: list[str] = []


class RankIn(BaseModel):
    weights: dict[str, float] = Field(min_length=1, max_length=12)  # metric key -> -5..5
    filters: RankFilters = RankFilters()
    limit: int = Field(default=25, ge=1, le=100)


class RankedPlayer(BaseModel):
    rank: int
    player: PlayerRow
    score: float  # 0-100
    contributions: list[dict[str, Any]]  # [{metric,label,percentile,weight,contribution}]


class HiddenValuePlayer(BaseModel):
    player: PlayerRow
    index: float
    reasons: list[str]


class ScoutingReport(BaseModel):
    title: str
    content: str  # markdown
    sources: list[SourceRef]
    provider: str
    is_fallback: bool
    generated_at: dt.datetime


# --------------------------------------------------------------------------------- analyst ------
class SourceRef(BaseModel):
    id: str  # citation marker used in the text, e.g. "S1"
    kind: Literal["query", "document"]
    title: str
    detail: str  # what was queried or the retrieved passage
    link: str | None = None  # in-app route, e.g. /players/123
    score: float | None = None
    data: list[dict[str, Any]] | None = None  # small table behind a structured answer


class AnalystStatus(BaseModel):
    provider: str
    model: str | None
    is_fallback: bool
    message: str
    embedding_model: str
    indexed_documents: int


class ChatSessionOut(ApiModel):
    id: UUID
    title: str
    created_at: dt.datetime


class ChatMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class ChatMessageOut(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    sources: list[SourceRef] = []
    provider: str | None = None
    is_fallback: bool = False
    suggestions: list[str] = []
    created_at: dt.datetime


class ChatSessionDetail(ChatSessionOut):
    messages: list[ChatMessageOut]


# ------------------------------------------------------------------------- explain/anomaly ------
class GlobalExplanation(BaseModel):
    model: str
    label: str
    algorithm: str
    version: str
    method: str
    importances: list[dict[str, Any]]  # [{feature,label,importance,direction?,group}]
    dependence: list[dict[str, Any]]  # [{feature,label,points:[{value,shap}]}] top features
    limitations: list[str]


class AnomalyOut(BaseModel):
    id: int
    entity_kind: Literal["player_match", "player_season", "match"]
    method: Literal["isolation_forest", "autoencoder"]
    score: float
    direction: str
    summary: str
    drivers: list[dict[str, Any]]
    player: dict[str, Any] | None  # {id (season id), player_id, name, team}
    match: MatchRow | None


class AnomalyPage(Page[AnomalyOut]):
    disclaimer: str


# ------------------------------------------------------------------------------ operations ------
class JobOut(ApiModel):
    id: UUID
    kind: str
    title: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    progress: float
    stage: str
    result: dict[str, Any] | None
    error: str | None
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None


class JobLogOut(ApiModel):
    id: int
    created_at: dt.datetime
    level: str
    message: str


class VideoMedia(BaseModel):
    annotated_video_url: str | None
    thumbnail_url: str | None
    source_video_url: str | None


class VideoAnalysisOut(BaseModel):
    job: JobOut  # job.result follows computer_vision.pipeline.VideoResult
    media: VideoMedia


class ModelVersionOut(ApiModel):
    id: int
    name: str
    version: str
    algorithm: str
    task: str
    metrics: dict[str, Any]
    params: dict[str, Any]
    report: dict[str, Any]
    mlflow_run_id: str | None
    data_version: str
    is_active: bool
    trained_at: dt.datetime


class ExperimentRun(BaseModel):
    run_id: str
    name: str
    experiment: str
    status: str
    started_at: dt.datetime
    duration_seconds: float | None
    metrics: dict[str, float]
    params: dict[str, str]
    tags: dict[str, str]


class TrainIn(BaseModel):
    pipeline: Literal["match_outcome", "xg", "players", "anomaly", "deep", "all"]


class DriftReport(BaseModel):
    generated_at: dt.datetime
    reference_period: str
    current_period: str
    dataset_drift: bool
    drifted_share: float
    features: list[dict[str, Any]]  # [{feature,label,method,score,threshold,drifted,reference_mean,current_mean}]
    engine: str  # "evidently x.y.z"


class PerformancePoint(BaseModel):
    period: str  # YYYY-MM
    matches: int
    log_loss: float
    accuracy: float
    baseline_log_loss: float | None  # Elo-only model on the same matches


class MonitoringOut(BaseModel):
    drift: DriftReport | None
    performance: list[PerformancePoint]
    predictions_served: int
    median_latency_ms: float | None


class DatasetOut(ApiModel):
    id: int
    name: str
    kind: str
    origin: Literal["builtin", "upload"]
    licence: str | None
    source_url: str | None
    sha256: str | None
    size_bytes: int | None
    row_count: int | None
    profile: dict[str, Any]
    status: str
    created_at: dt.datetime


class ComponentStatus(BaseModel):
    name: str
    status: Literal["ok", "degraded", "down"]
    detail: str


class SystemStatus(BaseModel):
    version: str
    environment: str
    components: list[ComponentStatus]
    hardware: dict[str, Any]  # cpu, ram_gb, gpu, cuda, disk_free_gb
    counts: dict[str, int]
    active_models: list[ModelVersionOut]


TeamDetail.model_rebuild()
ScoutingReport.model_rebuild()
