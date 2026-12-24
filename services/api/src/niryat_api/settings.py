"""All configuration, read from environment variables that start with ``NIRYAT_`` or from ``.env``."""

from __future__ import annotations

import secrets
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict
from tradecore.library import shared_dir as find_shared_dir

from niryat_api.cloud.parameters import ParameterStore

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
    #: Search models. Container images bring them along. Empty means a folder inside the shared folder.
    models_dir: Path | None = None
    #: Models, trade documents and their search index. All stages on one computer share it, so that nothing is stored
    #: twice. Empty means: the nearest folder named "shared" (see tradecore.library).
    shared_dir: Path | None = None
    #: Built web app to serve from the API. Empty in the cloud, where a CDN serves it.
    web_dist: Path | None = None

    #: Empty means SQLite inside ``state_dir``.
    database_url: str = ""
    #: Direct address for ``niryat prepare``, if ``database_url`` leads to a pooler. Changes of the structure need a session.
    migration_database_url: str = ""
    database_pool_size: int = 5
    migrate_on_start: bool = True

    rules_engine_url: str = "http://127.0.0.1:8081"
    rules_engine_timeout_s: float = 10.0
    #: Sign requests with AWS SigV4 when the engine is a private Lambda function URL.
    rules_engine_aws_region: str = ""

    #: Public host names, separated by commas. The MCP endpoint refuses requests for any other name.
    allowed_hosts: str = ""
    #: Header in which our own proxy passes on the address of the visitor. Empty when visitors connect directly.
    client_ip_header: str = ""
    #: Answer only requests with this key in the header "x-niryat-edge", and send it to the rules engine too. For servers
    #: with a public address that only our own proxy should use.
    edge_key: SecretStr = SecretStr("")
    #: Offer the tools to other AI programs under /mcp. Loading the library for it takes a second of computing time.
    serve_mcp: bool = True
    #: Run background jobs inside the API process. Turn it off when a separate worker does that.
    run_worker: bool = True
    #: Amazon SQS queue that announces new jobs. Empty means that a worker looks into the table every two seconds.
    job_queue_url: str = ""
    #: Let the worker look for official news once a day. Off by default, so a local copy does not call other sites.
    watch_daily: bool = False

    jwt_secret: SecretStr = SecretStr("")
    session_minutes: int = 720
    allow_signup: bool = True
    #: Attempts to sign in or up within five minutes. An office or a mobile network can share one address.
    sign_in_limit_email: int = 10
    sign_in_limit_address: int = 100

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
    #: Which senses the app has. "auto" means: whatever the provider of the language model offers.
    speech: Literal["auto", "off", "ollama"] = "auto"
    vision: Literal["auto", "off", "ollama"] = "auto"
    max_upload_mb: int = 10
    ollama_url: str = "http://127.0.0.1:11434"
    aws_region: str = "ap-south-1"
    daily_question_limit: int = 40
    #: What all users together may spend on models per day. After that rules and templates answer. 0 means no limit.
    daily_budget_usd: float = 0
    #: For visitors who have not created an account yet.
    guest_question_limit: int = 20
    max_answer_tokens: int = 1200

    embedder: Literal["fastembed", "ollama", "hashing", "cloudflare"] = "fastembed"
    #: Empty means the default of the embedder: a small English model for fastembed, bge-m3 for Ollama.
    embedding_model: str = ""
    #: Address of the models on Workers AI, with the id of the account, and a token that may use them.
    cloudflare_ai_url: str = ""
    cloudflare_token: SecretStr = SecretStr("")
    index_backend: IndexBackend = "faiss"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2-int8"
    rerank: bool = True
    #: Search the official documents too, if they are in the shared folder.
    search_library: bool = True
    databricks_search_endpoint: str = ""
    databricks_search_index: str = ""

    mlflow_tracking_uri: str = ""
    mlflow_experiment: str = "niryatpath-assistant"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """The first source wins. The parameter store does nothing unless NIRYAT_PARAMETERS names a folder."""
        return init_settings, env_settings, dotenv_settings, ParameterStore(settings_cls)

    @property
    def model_folder(self) -> Path:
        return self.models_dir or self.shared / "models"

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
