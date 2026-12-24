"""SQLAlchemy ORM models: the single source of truth for the relational schema.

Conventions: pitch coordinates are StatsBomb's 120 x 80, always attacking left to right.
JSONB is used only for nested payloads that are read whole (grids, networks, reports).
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _now() -> Mapped[dt.datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ------------------------------------------------------------------------------- identity ------
class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role in ('admin','analyst')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="analyst")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    preferences: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[dt.datetime] = _now()


# ------------------------------------------------------------------------------- football ------
class Competition(Base):
    __tablename__ = "competitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8), unique=True)  # division code used in results files, e.g. E0
    name: Mapped[str] = mapped_column(String(80))
    country: Mapped[str] = mapped_column(String(80))
    statsbomb_id: Mapped[int | None] = mapped_column(Integer, unique=True)


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("name", "country", name="uq_team_name_country"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), index=True)  # display name
    source_name: Mapped[str] = mapped_column(String(80))  # canonical name used to match incoming files
    country: Mapped[str] = mapped_column(String(80))
    statsbomb_id: Mapped[int | None] = mapped_column(Integer, unique=True)


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (
        UniqueConstraint("competition_id", "season", "home_team_id", "away_team_id", name="uq_match_fixture"),
        CheckConstraint("home_team_id <> away_team_id", name="ck_match_teams_differ"),
        CheckConstraint("result in ('H','D','A')", name="ck_match_result"),
        Index("ix_matches_comp_season_date", "competition_id", "season", "date"),
        Index("ix_matches_home_date", "home_team_id", "date"),
        Index("ix_matches_away_date", "away_team_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    competition_id: Mapped[int] = mapped_column(ForeignKey("competitions.id"))
    season: Mapped[str] = mapped_column(String(9), index=True)  # "2015/2016"
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    home_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    home_goals: Mapped[int]
    away_goals: Mapped[int]
    result: Mapped[str] = mapped_column(String(1))
    home_goals_ht: Mapped[int | None]
    away_goals_ht: Mapped[int | None]
    # match statistics are derived from event data, so they exist only for event matches
    home_shots: Mapped[int | None]
    away_shots: Mapped[int | None]
    home_shots_on_target: Mapped[int | None]
    away_shots_on_target: Mapped[int | None]
    home_corners: Mapped[int | None]
    away_corners: Mapped[int | None]
    home_fouls: Mapped[int | None]
    away_fouls: Mapped[int | None]
    home_yellows: Mapped[int | None]
    away_yellows: Mapped[int | None]
    home_reds: Mapped[int | None]
    away_reds: Mapped[int | None]
    referee: Mapped[str | None] = mapped_column(String(120))
    # populated only for matches with StatsBomb event data
    statsbomb_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    home_xg: Mapped[float | None]
    away_xg: Mapped[float | None]
    home_possession: Mapped[float | None]  # percent
    away_possession: Mapped[float | None]
    stadium: Mapped[str | None] = mapped_column(String(160))

    competition: Mapped[Competition] = relationship()
    home_team: Mapped[Team] = relationship(foreign_keys=[home_team_id])
    away_team: Mapped[Team] = relationship(foreign_keys=[away_team_id])


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)  # StatsBomb player id
    name: Mapped[str] = mapped_column(String(160), index=True)
    short_name: Mapped[str] = mapped_column(String(120), index=True)
    country: Mapped[str | None] = mapped_column(String(80))
    position: Mapped[str] = mapped_column(String(40))  # most-played StatsBomb position
    position_group: Mapped[str] = mapped_column(String(4), index=True)  # GK DF MF FW


# Counting stats shared by the per-match and per-season tables.
STAT_COLUMNS: tuple[str, ...] = (
    "goals", "np_goals", "assists", "shots", "shots_on_target", "xg", "npxg", "xa", "key_passes",
    "passes", "passes_completed", "progressive_passes", "passes_final_third", "passes_into_box",
    "crosses", "crosses_completed", "long_balls", "long_balls_completed", "through_balls",
    "carries", "progressive_carries", "carry_distance", "dribbles", "dribbles_completed",
    "touches", "touches_in_box", "tackles", "tackles_won", "interceptions", "blocks", "clearances",
    "pressures", "counterpressures", "ball_recoveries", "aerials_won", "aerials_lost",
    "fouls_committed", "fouls_won", "yellow_cards", "red_cards", "dispossessed", "miscontrols",
    "saves", "shots_on_target_faced", "goals_conceded", "xg_faced",
)
FLOAT_STATS = {"xg", "npxg", "xa", "carry_distance", "xg_faced"}


class PlayerMatchStats(Base):
    __tablename__ = "player_match_stats"
    __table_args__ = (Index("ix_pms_match", "match_id"), Index("ix_pms_team", "team_id"))

    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    position: Mapped[str] = mapped_column(String(40))
    started: Mapped[bool]
    minutes: Mapped[float]


class PlayerSeasonStats(Base):
    __tablename__ = "player_season_stats"
    __table_args__ = (
        UniqueConstraint("player_id", "competition_id", "season", name="uq_pss_player_comp_season"),
        Index("ix_pss_team", "team_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    competition_id: Mapped[int] = mapped_column(ForeignKey("competitions.id"))
    season: Mapped[str] = mapped_column(String(9))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))  # team with most minutes
    position: Mapped[str] = mapped_column(String(40))
    position_group: Mapped[str] = mapped_column(String(4))
    matches: Mapped[int]
    starts: Mapped[int]
    minutes: Mapped[float]
    # 12 x 8 touch grid over the 120 x 80 pitch, rows = length bins, normalised to sum to 1
    touch_grid: Mapped[list | None] = mapped_column(JSONB)

    player: Mapped[Player] = relationship()
    team: Mapped[Team] = relationship()
    competition: Mapped[Competition] = relationship()


for _table in (PlayerMatchStats, PlayerSeasonStats):
    for _col in STAT_COLUMNS:
        _type = Float if _col in FLOAT_STATS else Integer
        setattr(_table, _col, mapped_column(_type, nullable=False, server_default="0"))


class Shot(Base):
    __tablename__ = "shots"
    __table_args__ = (Index("ix_shots_match", "match_id"), Index("ix_shots_player", "player_id"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # StatsBomb event id
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    assist_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    period: Mapped[int]
    minute: Mapped[int]
    second: Mapped[int]
    x: Mapped[float]
    y: Mapped[float]
    xg: Mapped[float]  # StatsBomb's published xG
    outcome: Mapped[str] = mapped_column(String(24))
    is_goal: Mapped[bool]
    body_part: Mapped[str] = mapped_column(String(16))
    technique: Mapped[str] = mapped_column(String(24))
    shot_type: Mapped[str] = mapped_column(String(16))
    play_pattern: Mapped[str] = mapped_column(String(24))
    under_pressure: Mapped[bool]
    first_time: Mapped[bool]
    one_on_one: Mapped[bool]
    # derived from the freeze frame; null when no freeze frame was published (e.g. penalties)
    defenders_in_cone: Mapped[int | None]
    keeper_distance: Mapped[float | None]


class MatchTeamAnalysis(Base):
    """Event-derived per-team payloads that the match page reads whole."""

    __tablename__ = "match_team_analysis"

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    formation: Mapped[str | None] = mapped_column(String(12))
    passes: Mapped[int]
    pass_accuracy: Mapped[float]  # percent
    pressures: Mapped[int]
    ppda: Mapped[float | None]
    # {"nodes":[{player_id,name,x,y,passes}], "edges":[{source,target,count}]}: starters, until first sub
    pass_network: Mapped[dict] = mapped_column(JSONB)
    touch_grid: Mapped[list] = mapped_column(JSONB)


# ---------------------------------------------------------------------------- ML products ------
class PlayerProfile(Base):
    """Outputs of the player models, one row per player season with enough minutes."""

    __tablename__ = "player_profiles"

    season_stats_id: Mapped[int] = mapped_column(
        ForeignKey("player_season_stats.id", ondelete="CASCADE"), primary_key=True
    )
    model_version: Mapped[str] = mapped_column(String(64))
    performance_score: Mapped[float] = mapped_column(Float, index=True)  # 0-100 within position group
    # {"finishing":71.2,"creation":..}: 0-100 percentile style components behind the score
    score_components: Mapped[dict] = mapped_column(JSONB)
    percentiles: Mapped[dict] = mapped_column(JSONB)  # metric -> 0-100 within position group
    cluster_id: Mapped[int]
    cluster_label: Mapped[str] = mapped_column(String(60), index=True)
    pca_x: Mapped[float]
    pca_y: Mapped[float]
    # Output-versus-exposure index. NOT a market value: the platform holds no price data.
    hidden_value_index: Mapped[float | None] = mapped_column(Float, index=True)
    hidden_value_reasons: Mapped[list] = mapped_column(JSONB, default=list)
    role_probabilities: Mapped[dict | None] = mapped_column(JSONB)  # from the touch-map CNN


class Anomaly(Base):
    __tablename__ = "anomalies"
    __table_args__ = (Index("ix_anomaly_kind_score", "entity_kind", "score"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_kind: Mapped[str] = mapped_column(String(16))  # player_match | player_season | match
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    match_id: Mapped[int | None] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    method: Mapped[str] = mapped_column(String(32))  # isolation_forest | autoencoder
    score: Mapped[float]  # 0-1, higher = more unusual
    direction: Mapped[str] = mapped_column(String(24))  # exceptional | poor | unusual_profile | data_quality
    # [{"feature","label","value","typical","z"}], most unusual first
    drivers: Mapped[list] = mapped_column(JSONB)
    summary: Mapped[str] = mapped_column(Text)
    model_version: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[dt.datetime] = _now()


class ModelVersion(Base):
    """Registry row for every trained artifact. The files live under settings.models_dir."""

    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_model_name_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), index=True)  # e.g. match_outcome
    version: Mapped[str] = mapped_column(String(64))
    algorithm: Mapped[str] = mapped_column(String(64))
    task: Mapped[str] = mapped_column(String(32))
    metrics: Mapped[dict] = mapped_column(JSONB)
    params: Mapped[dict] = mapped_column(JSONB)
    report: Mapped[dict] = mapped_column(JSONB, default=dict)  # confusion matrices, curves, comparison
    artifact_path: Mapped[str] = mapped_column(String(400))  # relative to models_dir
    mlflow_run_id: Mapped[str | None] = mapped_column(String(64))
    data_version: Mapped[str] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    trained_at: Mapped[dt.datetime] = _now()


class PredictionLog(Base):
    __tablename__ = "prediction_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[dt.datetime] = _now()
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    home_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    model_version: Mapped[str] = mapped_column(String(64))
    features: Mapped[dict] = mapped_column(JSONB)
    output: Mapped[dict] = mapped_column(JSONB)
    latency_ms: Mapped[float]


# ------------------------------------------------------------------------------ operations ------
class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(32))  # match_results | player_stats | other
    origin: Mapped[str] = mapped_column(String(16))  # builtin | upload
    licence: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String(400))
    stored_path: Mapped[str | None] = mapped_column(String(400))
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int | None]
    row_count: Mapped[int | None]
    # {"columns":[{name,dtype,missing_pct,unique,min,max,sample}],"issues":[..],"duplicates":n}
    profile: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16))  # validated | invalid | ingested
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = _now()


class Job(Base):
    """Every asynchronous task: video analysis, training, ingestion, drift report."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status in ('queued','running','succeeded','failed','cancelled')", name="ck_job_status"),
        Index("ix_jobs_kind_created", "kind", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(32))  # video | training | ingestion | drift
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)  # 0-1
    stage: Mapped[str] = mapped_column(String(120), default="")
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = _now()
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class JobLog(Base):
    __tablename__ = "job_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[dt.datetime] = _now()
    level: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(Text)


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[dt.datetime] = _now()

    messages: Mapped[list[ChatMessage]] = relationship(
        order_by="ChatMessage.id", cascade="all, delete-orphan"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)  # provider, sources, tool calls
    created_at: Mapped[dt.datetime] = _now()
