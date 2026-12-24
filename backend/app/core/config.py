from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    mongo_user: str | None = None
    mongo_password: SecretStr | None = Field(
        default=None,
        repr=False,
    )
    mongo_cluster: str | None = None
    database_name: str = "finsight_db"
    gemini_api_keys: Annotated[list[SecretStr], NoDecode] = Field(
        default_factory=list,
        repr=False,
    )
    gemini_api_key: SecretStr | None = Field(default=None, repr=False)
    # Numbered aliases are kept for existing deployments that already use
    # GEMINI_API_KEY_1, GEMINI_API_KEY_2, and GEMINI_API_KEY_3.
    gemini_api_key_1: SecretStr | None = Field(default=None, repr=False)
    gemini_api_key_2: SecretStr | None = Field(default=None, repr=False)
    gemini_api_key_3: SecretStr | None = Field(default=None, repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dim: int = Field(default=768, ge=128, le=3072)
    gemini_embedding_batch_size: int = Field(default=100, ge=1, le=100)
    gemini_request_timeout_seconds: float = Field(default=30.0, gt=0)
    gemini_max_output_tokens: int = Field(default=1024, ge=1, le=65536)
    chroma_persist_directory: str = Field(
        default_factory=lambda: str(
            (Path(__file__).resolve().parents[2] / "chroma_db").resolve()
        ),
        description="Canonical absolute path to Chroma persistent store.",
    )
    chroma_collection_name: str = "finsight_knowledge"
    rag_max_chunks: int = 2000
    rag_top_k: int = 6
    rag_min_score: float = Field(default=0.55, ge=0.0, le=1.0)
    rag_chunk_size: int = 1000
    rag_chunk_overlap: int = 150
    rag_context_max_chars: int = Field(default=12000, ge=1000, le=100000)
    rag_debug_context: bool = False

    # Optional Redis Cache for RAG
    redis_enabled: bool = False
    redis_url: SecretStr | None = Field(default=None, repr=False)
    cache_ttl_seconds: int = Field(default=3600, ge=1)

    # Transaction validation limits & thresholds (authoritative central config)
    max_inflow_amount: float = Field(default=100_000_000.0, gt=0)
    max_outflow_amount_without_budget: float = Field(default=100_000_000.0, gt=0)
    transaction_date_floor_years: int = Field(default=10, ge=1, le=100)
    category_min_length: int = Field(default=2, ge=1)
    category_max_length: int = Field(default=30, ge=2)
    description_max_length: int = Field(default=200, ge=1)
    duplicate_window_seconds: float = Field(default=5.0, ge=0.5)
    duplicate_allowed_count: int = Field(default=2, ge=0)
    duplicate_confirm_ratio: float = Field(default=0.50, ge=0.0, le=1.0)

    # Auth & Security settings
    environment: str = Field(default="dev", alias="ENV")
    jwt_secret: str = Field(default="", repr=False)
    jwt_algorithm: str = "HS256"  # Hash-based Message Authentication Code
    access_token_expire_minutes: int = Field(default=15, ge=1)
    refresh_token_expire_days: int = Field(default=7, ge=1)
    remember_me_days: int = Field(default=30, ge=1)
    max_active_sessions_per_user: int = Field(default=3, ge=1)
    login_max_attempts: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)
    rate_limit_default: str = "300/minute"
    import_staging_ttl_seconds: int = Field(default=1800, ge=60)
    argon2_time_cost: int = Field(default=3, ge=1)
    argon2_memory_cost: int = Field(default=65536, ge=8192)
    argon2_parallelism: int = Field(default=4, ge=1)
    argon2_hash_len: int = Field(default=32, ge=16)
    argon2_salt_len: int = Field(default=16, ge=8)
    cookie_secure: bool = False
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "http://127.0.0.1:5500",
            "http://localhost:5500",
            "http://localhost:3000",
        ]
    )
    trusted_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "localhost",
            "127.0.0.1",
            "testserver",
            "test",
            "*.localhost",
        ]
    )

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        clean = (value or "").strip()
        if not clean or len(clean) < 32:
            raise ValueError(
                "JWT_SECRET is missing or under 32 characters. App refuses to start without a secure secret key of at least 32 characters."
            )
        placeholders = {
            "change_this_to_a_secure_random_key_of_at_least_32_chars_in_production",
            "your_secret_key_here_must_be_at_least_32_chars",
            "secret_key_placeholder_must_be_changed",
            "your-secret-key-here-must-be-at-least-32-chars",
            "changeme",
            "placeholder",
        }
        lower = clean.lower()
        if clean in placeholders or any(
            p in lower
            for p in (
                "change_this",
                "changeme",
                "placeholder",
                "your_secret_key",
                "secret_key_placeholder",
            )
        ):
            raise ValueError(
                "JWT_SECRET is set to an insecure placeholder. App refuses to start."
            )
        return clean

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value):
        if value is None:
            return [
                "http://localhost:8000",
                "http://127.0.0.1:8000",
                "http://localhost:3000",
            ]
        if isinstance(value, str):
            clean = value.strip()
            if clean.startswith("[") and clean.endswith("]"):
                import json

                try:
                    return json.loads(clean)
                except Exception:
                    pass
            return [origin.strip() for origin in clean.split(",") if origin.strip()]
        if isinstance(value, (list, tuple, set)):
            return list(value)
        return value

    @field_validator("gemini_api_keys", mode="before")
    @classmethod
    def parse_gemini_api_keys(cls, value):
        if value is None:
            return []
        candidates = value.split(",") if isinstance(value, str) else value
        if not isinstance(candidates, (list, tuple, set)):
            raise ValueError("GEMINI_API_KEYS must be a comma-separated string.")

        unique: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            if isinstance(candidate, SecretStr):
                candidate = candidate.get_secret_value()
            key = str(candidate).strip()
            if key and key not in seen:
                seen.add(key)
                unique.append(key)
        return unique

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def strip_legacy_gemini_key(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("chroma_persist_directory", mode="after")
    @classmethod
    def resolve_chroma_persist_directory(cls, value: str) -> str:
        path = Path(value)
        if not path.is_absolute():
            backend_dir = Path(__file__).resolve().parents[2]
            return str((backend_dir / path).resolve())
        return str(path.resolve())

    def configured_gemini_keys(self) -> list[SecretStr]:
        numbered = [
            key
            for key in (
                self.gemini_api_key_1,
                self.gemini_api_key_2,
                self.gemini_api_key_3,
            )
            if key is not None
        ]
        candidates = numbered or list(self.gemini_api_keys)
        if not candidates and self.gemini_api_key:
            candidates = [self.gemini_api_key]

        unique: list[SecretStr] = []
        seen: set[str] = set()
        for candidate in candidates:
            value = candidate.get_secret_value().strip()
            if value and value not in seen:
                seen.add(value)
                unique.append(SecretStr(value))
        return unique

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
