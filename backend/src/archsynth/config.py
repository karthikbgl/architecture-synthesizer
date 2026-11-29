"""12-Factor environment-driven application configuration."""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings strictly loaded from environment variables (12-Factor #3)."""

    model_config = SettingsConfigDict(
        env_prefix="ARCHSYNTH_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "archsynth"
    env: str = Field(default="development", pattern="^(development|test|staging|production)$")
    log_level: str = "INFO"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: List[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Persistence (12-Factor #4 Backing Service)
    database_url: str = "sqlite:///./data/archsynth.db"

    # Auth & Encryption
    jwt_secret_key: str = Field(default="")
    jwt_algorithm: str = Field(default="HS256", pattern="^(HS256|HS384|HS512)$")
    jwt_expire_minutes: int = Field(default=60, ge=5, le=1440)
    secret_encryption_key: str = Field(default="")
    default_identity_provider: str = "local"
    bootstrap_superuser_email: str = "superuser@archsynth.local"
    bootstrap_superuser_password: str = "SuperUser123!"  # noqa: S105  # nosec B105
    bootstrap_architect_email: str = "architect@archsynth.local"
    bootstrap_architect_password: str = "Architect123!"  # noqa: S105  # nosec B105

    # Security Controls
    allowed_local_roots: List[str] = Field(default_factory=lambda: ["."])
    allow_private_network_urls: bool = False
    allowed_private_hosts: List[str] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "ollama", "auto-ontology"]
    )
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    upload_dir: str = "./data/uploads"
    artifact_store_dir: str = "./data/artifact_store"

    # Defaults for Pluggable Engines
    default_llm_provider: str = "mock"
    default_ontology_engine: str = "native_graph"
    default_eval_engine: str = "native_eval"
    default_telemetry_provider: str = "langfuse"
    default_template_id: str = "tpl-enterprise-calm-langgraph"

    # External Optional Service Endpoints (non-prefixed aliases supported via properties)
    auto_ontology_base_url: Optional[str] = None
    auto_ontology_api_token: Optional[str] = None
    auto_ontology_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    langfuse_host: Optional[str] = None
    langfuse_public_key: Optional[str] = None
    langfuse_secret_key: Optional[str] = None
    pypi_index_url: str = Field(
        default="https://pypi.org/simple",
        description="PyPI index/proxy URL (defaults to public PyPI).",
    )

    @field_validator("jwt_secret_key", mode="after")
    @classmethod
    def ensure_jwt_secret(cls, value: str, info: object) -> str:
        """Guarantee a strong JWT secret; reject empty/weak values in production."""
        env = getattr(info, "data", {}).get("env", "development")
        if value and len(value) >= 32:
            return value
        if env == "production":
            raise ValueError("ARCHSYNTH_JWT_SECRET_KEY must be >= 32 characters in production")
        data = getattr(info, "data", {})
        seed = f"jwt:{data.get('app_name', 'archsynth')}:{data.get('database_url', 'dev')}"
        return hashlib.sha256(seed.encode("utf-8")).hexdigest()

    @field_validator("secret_encryption_key", mode="after")
    @classmethod
    def ensure_encryption_key(cls, value: str, info: object) -> str:
        """Guarantee a valid 32-byte urlsafe base64 Fernet key."""
        env = getattr(info, "data", {}).get("env", "development")
        if value:
            try:
                decoded = base64.urlsafe_b64decode(value.encode("utf-8"))
                if len(decoded) == 32:
                    return value
            except Exception:
                if env == "production":
                    raise ValueError(
                        "ARCHSYNTH_SECRET_ENCRYPTION_KEY must be a valid Fernet key in production"
                    ) from None
            # Derive deterministic Fernet key in non-production from supplied passphrase
            if env != "production":
                digest = hashlib.sha256(value.encode("utf-8")).digest()
                return base64.urlsafe_b64encode(digest).decode("utf-8")
            raise ValueError("ARCHSYNTH_SECRET_ENCRYPTION_KEY must be a valid 32-byte Fernet key")
        if env == "production":
            raise ValueError("ARCHSYNTH_SECRET_ENCRYPTION_KEY is required in production")
        data = getattr(info, "data", {})
        seed = f"{data.get('app_name', 'archsynth')}:{data.get('database_url', 'dev')}"
        digest = hashlib.sha256(seed.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest).decode("utf-8")

    def resolved_allowed_roots(self) -> List[Path]:
        """Return resolved filesystem root directories allowed for local folder scanning."""
        roots = [Path(root).expanduser().resolve() for root in self.allowed_local_roots]
        upload_root = Path(self.upload_dir).expanduser().resolve()
        if upload_root not in roots:
            roots.append(upload_root)
        if self.env == "development" and self.allowed_local_roots == ["."]:
            home_dir = Path.home().resolve()
            if home_dir not in roots:
                roots.append(home_dir)
        return roots


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear settings cache (used in tests and config reloads)."""
    get_settings.cache_clear()
