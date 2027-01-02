"""Runtime configuration.

LLM and database choices are independent environment axes; embeddings are
always OpenCode `qwen3-embedding-8b` so stored pgvector rows stay compatible.
"""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str | None = None
    supabase_db_url: str | None = None
    database_ssl: bool = False
    llm_provider: Literal["ollama", "gemini", "opencode"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b-instruct"
    ollama_num_ctx: int = 4096
    ollama_keep_alive: str = "30m"
    ollama_warmup: bool = True
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    opencode_api_key: str | None = None
    opencode_base_url: str = "https://opencode.ai/inference"
    opencode_model: str = "deepseek-v4.1-flash"
    opencode_embedding_model: str = "qwen3-embedding-8b"
    local_embedding_model: str = "qalbu-e5-base-v1"
    local_embedding_dir: str | None = None
    opencode_reasoning_effort: str | None = None
    quran_corpus: str = Field(
        default="qalbu-kemenag-v1",
        validation_alias="QALBU_CORPUS",
        min_length=1,
    )
    embedding_dimensions: int = 768
    kemenag_api_base_url: str = "https://quran-api.lpmqkemenag.id/alquran/data"
    kemenag_username: str | None = None
    kemenag_password: str | None = None
    kemenag_token: str | None = None
    quranenc_translation_key: str = Field(
        default="indonesian_affairs",
        validation_alias="QURANENC_TRANSLATION_KEY",
    )
    hadeethenc_language: str = Field(
        default="id",
        validation_alias="HADEETHENC_LANGUAGE",
    )
    min_retrieval_score: float = 0.32
    top_k_retrieval: int = 15
    retrieval_parent_k: int = 4
    retrieval_mode: Literal["vector", "hybrid"] = "hybrid"
    min_hadith_score: float = 0.55
    max_context_tokens: int = 1800
    request_timeout_seconds: float = 240
    chat_rate_limit_per_minute: int = 10
    allowed_origins: str = "http://localhost:8000"
    trust_proxy_headers: bool = False
    qalbu_profile: str = "local"
    crisis_line: str | None = None
    crisis_line_label: str = "Layanan darurat setempat"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    session_secret: str | None = None
    session_ttl_seconds: int = 60 * 60 * 24 * 7
    telegram_bot_token: str | None = None
    telegram_allowed_chat_ids: str | None = None
    redis_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("REDIS_URL", "KV_URL", "UPSTASH_REDIS_URL"),
    )
    redis_prefix: str = "qalbu:"
    log_level: str = "INFO"

    @field_validator("local_embedding_dir", mode="before")
    @classmethod
    def blank_local_embedding_dir_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("opencode_reasoning_effort", mode="before")
    @classmethod
    def blank_reasoning_effort_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def embedding_dimension_matches_vector_schema(self) -> "Settings":
        if self.embedding_dimensions != 768:
            raise ValueError(
                "EMBEDDING_DIMENSIONS must remain 768 until the pgvector column "
                "and match_quran_chunks function are migrated together."
            )
        return self

    @model_validator(mode="after")
    def google_auth_config_is_coherent(self) -> "Settings":
        values = [
            self.google_client_id,
            self.google_client_secret,
            self.session_secret,
        ]
        if any(values) and not all(values):
            raise ValueError(
                "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and SESSION_SECRET must be "
                "set together, or all left empty to keep chat open."
            )
        if self.session_secret and len(self.session_secret) < 32:
            raise ValueError("SESSION_SECRET must be at least 32 characters.")
        return self

    @property
    def uses_local_embeddings(self) -> bool:
        return bool(self.local_embedding_dir)

    @property
    def database_dsn(self) -> str | None:
        """Supabase wins so a local DATABASE_URL cannot shadow the cloud DB."""
        return self.supabase_db_url or self.database_url

    @property
    def configured_for_rag(self) -> bool:
        return bool(self.database_dsn)

    @property
    def requires_database_ssl(self) -> bool:
        if self.database_ssl:
            return True
        host = urlsplit(self.database_dsn or "").hostname or ""
        return "supabase.co" in host or "supabase.com" in host

    @property
    def google_auth_enabled(self) -> bool:
        return bool(
            self.google_client_id and self.google_client_secret and self.session_secret
        )

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.allowed_origins.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
