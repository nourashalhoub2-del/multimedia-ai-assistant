"""Environment-based application settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", _REPO_ROOT / ".env.example"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="multimedia-ai-assistant-api", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    app_debug: bool = Field(default=True, alias="APP_DEBUG")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")

    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:8081",
        alias="CORS_ORIGINS",
    )

    vlm_provider: str = Field(default="mock", alias="VLM_PROVIDER")
    vlm_timeout_seconds: int = Field(default=30, alias="VLM_TIMEOUT_SECONDS")
    mock_ocr_confidence_threshold: float = Field(
        default=0.75,
        alias="MOCK_OCR_CONFIDENCE_THRESHOLD",
    )
    mock_detection_confidence_threshold: float = Field(
        default=0.60,
        alias="MOCK_DETECTION_CONFIDENCE_THRESHOLD",
    )

    livekit_api_key: str = Field(default="", alias="LIVEKIT_API_KEY")
    livekit_api_secret: str = Field(default="", alias="LIVEKIT_API_SECRET")
    livekit_url: str = Field(default="", alias="LIVEKIT_URL")
    livekit_token_ttl_seconds: int = Field(
        default=3600,
        alias="LIVEKIT_TOKEN_TTL_SECONDS",
        ge=60,
        le=86400,
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
