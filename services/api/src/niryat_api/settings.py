"""All configuration, read from environment variables that start with ``NIRYAT_`` or from ``.env``."""

from __future__ import annotations

import secrets
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from tradecore.library import shared_dir as find_shared_dir

LlmProvider = Literal["offline", "ollama", "anthropic", "bedrock", "databricks"]
IndexBackend = Literal["faiss", "chroma", "pgvector", "databricks"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NIRYAT_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "compose", "cloud"] = "local"
    version: str = "0.1.0"
    #: Git commit of the running build. Empty on a developer machine, where the source files are compared instead.
    release: str = ""
    log_json: bool = False
    #: Where a local installation keeps its database, indexes and generated secret.
    state_dir: Path = Path("var")
    #: Models, trade documents and their search index. All stages on one computer share it, so that nothing is stored
    #: twice. Empty means: the nearest folder named "shared" (see tradecore.library).
    shared_dir: Path | None = None
    #: Built web app to serve from the API. Empty in the cloud, where a CDN serves it.
    web_dist: Path | None = None

    #: Empty means SQLite inside ``state_dir``.
    database_url: str = ""
    database_pool_size: int = 5
    migrate_on_start: bool = True

    rules_engine_url: str = "http://127.0.0.1:8081"
    rules_engine_timeout_s: float = 10.0
    #: Sign requests with AWS SigV4 when the engine is a private Lambda function URL.
    rules_engine_aws_region: str = ""

    #: Public host names, separated by commas. The MCP endpoint refuses requests for any other name.
    allowed_hosts: str = ""
    #: Run background jobs inside the API process. Turn it off when a separate worker does that.
    run_worker: bool = True

    jwt_secret: SecretStr = SecretStr("")
    session_minutes: int = 720
    allow_signup: bool = True

    #: Planning date. The agreement is signed but not in force (see docs/research).
    entry_into_force: date = date(2027, 6, 1)
    #: Set this only after the EU and India have published the official start date.
    agreement_in_force: bool = False

    llm_provider: LlmProvider = "offline"
    #: Writes answers. Empty means the default of the provider.
    llm_model: str = ""
    #: Plans tool calls. Empty means the same model.
    llm_planner_model: str = ""
    #: Checks answers in an evaluation. Best a stronger model than the one that writes. Empty means the same model.
    llm_judge_model: str = ""
    #: Reads photos and scans. Empty means the model that writes answers.
    vision_model: str = ""
    #: Writes down speech. Empty means the model that writes answers.
    speech_model: str = ""
    #: Writes down Tamil: "<repository>@<revision>" in the shared folder of models. Empty means the model for speech.
    tamil_speech_model: str = (
        "OpenVoiceOS-Model-Exports/ai4bharat-indicconformer-ta-onnx@10e43940d12106763c3aebe1922b70d37fc0c6fd"
    )
    #: Which senses the app has. "auto" means: whatever the provider of the language model offers.
    speech: Literal["auto", "off", "ollama"] = "auto"
    vision: Literal["auto", "off", "ollama"] = "auto"
    max_upload_mb: int = 10
    ollama_url: str = "http://127.0.0.1:11434"
    aws_region: str = "ap-south-1"
    daily_question_limit: int = 40
    #: For visitors who have not created an account yet.
    guest_question_limit: int = 20
    max_answer_tokens: int = 1200

    embedder: Literal["fastembed", "ollama", "hashing"] = "fastembed"
    #: Empty means the default of the embedder: a small English model for fastembed, bge-m3 for Ollama.
    embedding_model: str = ""
    index_backend: IndexBackend = "faiss"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank: bool = True
    #: Search the official documents too, if they are in the shared folder.
    search_library: bool = True
    databricks_search_endpoint: str = ""
    databricks_search_index: str = ""

    mlflow_tracking_uri: str = ""
    mlflow_experiment: str = "niryatpath-assistant"

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            # Hosting providers hand out postgres:// URLs; SQLAlchemy needs the driver named.
            return self.database_url.replace("postgres://", "postgresql://", 1).replace(
                "postgresql://", "postgresql+psycopg://", 1
            )
        return f"sqlite+aiosqlite:///{(self.state_dir / 'niryat.db').as_posix()}"

    @property
    def is_postgres(self) -> bool:
        return self.sqlalchemy_url.startswith("postgresql")

    @property
    def shared(self) -> Path:
        """The shared folder, or the state folder of an installation that has none."""
        return self.shared_dir or find_shared_dir() or self.state_dir

    @property
    def models_dir(self) -> Path:
        return self.shared / "models"

    @property
    def secure_cookies(self) -> bool:
        return self.environment == "cloud"

    def signing_key(self) -> str:
        """The JWT key. A local installation creates its own, every other environment must provide one."""
        if key := self.jwt_secret.get_secret_value():
            return key
        if self.environment not in ("local", "test"):
            raise RuntimeError("Set NIRYAT_JWT_SECRET in this environment.")
        path = self.state_dir / "jwt.key"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        return path.read_text(encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    return Settings()
