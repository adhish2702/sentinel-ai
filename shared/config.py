"""Central runtime configuration for every SENTINEL AI package.

Engines (ml_engine, computer_vision, nlp_engine, ...) import settings from here and never from
``backend`` so that the dependency graph stays one-directional: shared <- engines <- backend.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_prefix="SENTINEL_", extra="ignore", case_sensitive=False
    )

    environment: str = "development"
    log_level: str = "INFO"

    # --- storage locations -------------------------------------------------------------------
    data_dir: Path = REPO_ROOT / "data"
    # Heavy, regenerable files (raw events, weights, uploads, MLflow store). Point this outside a
    # cloud-synced folder: OneDrive/Dropbox can lock or corrupt files that are written frequently.
    runtime_dir: Path = REPO_ROOT / ".runtime"

    # --- database ----------------------------------------------------------------------------
    database_url: str = "postgresql+psycopg://sentinel:sentinel@localhost:5432/sentinel"
    db_pool_size: int = 10

    # --- auth --------------------------------------------------------------------------------
    jwt_secret: str = ""
    jwt_expire_minutes: int = 720
    admin_email: str = "admin@sentinel.local"
    admin_password: str = ""
    allow_registration: bool = True

    # --- http --------------------------------------------------------------------------------
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    max_dataset_upload_mb: int = 50
    max_video_upload_mb: int = 500

    # --- LLM provider: "auto" picks anthropic -> openai_compatible -> grounded fallback --------
    llm_provider: str = "auto"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-6"
    openai_base_url: str = ""  # e.g. http://localhost:11434/v1 for Ollama
    openai_api_key: str = ""
    openai_model: str = ""
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # --- computer vision ---------------------------------------------------------------------
    yolo_model: str = "yolo11n.pt"
    cv_device: str = "auto"  # auto | cpu | cuda:0
    cv_max_frames: int = 1500

    # --- object storage for DVC and the Compose profile; the app stores its files locally -------
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""

    # --- mlflow ------------------------------------------------------------------------------
    mlflow_tracking_uri: str = ""
    mlflow_experiment: str = "sentinel-ai"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def events_dir(self) -> Path:
        """Raw StatsBomb event JSON (gzip). Hundreds of MB, so it lives in the runtime dir."""
        return self.runtime_dir / "data" / "raw" / "statsbomb"

    @property
    def models_dir(self) -> Path:
        return self.runtime_dir / "models"

    @property
    def storage_dir(self) -> Path:
        """Uploads and generated media (videos, annotated output)."""
        return self.runtime_dir / "storage"

    @property
    def resolved_mlflow_uri(self) -> str:
        if self.mlflow_tracking_uri:
            return self.mlflow_tracking_uri
        db = (self.runtime_dir / "mlflow.db").as_posix()
        return f"sqlite:///{db}"

    @property
    def mlflow_artifact_root(self) -> str:
        return (self.runtime_dir / "mlartifacts").as_uri()

    def ensure_dirs(self) -> None:
        for path in (
            self.raw_dir, self.processed_dir, self.events_dir, self.models_dir, self.storage_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
