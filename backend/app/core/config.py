"""Application configuration and logging setup."""

from __future__ import annotations

import logging
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application settings loaded from environment variables."""

    APP_NAME: str = "EV Charger Self-Healing System API"
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    SECRET_KEY: str = Field(..., min_length=16)

    DATABASE_URL: str = Field(..., min_length=1)
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=200)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=300)
    DB_POOL_RECYCLE: int = Field(default=1800, ge=30, le=86400)

    BACKEND_CORS_ORIGINS: str = "http://localhost:4200,http://127.0.0.1:4200"

    TELEMETRY_TEMP_MIN_C: float = Field(default=-40.0)
    TELEMETRY_TEMP_MAX_C: float = Field(default=120.0)

    SIMULATION_DEFAULT_INTERVAL_SECONDS: int = Field(default=5, ge=1, le=3600)
    SIMULATION_MIN_INTERVAL_SECONDS: int = Field(default=1, ge=1, le=3600)
    SIMULATION_MAX_INTERVAL_SECONDS: int = Field(default=3600, ge=1, le=86400)
    SIMULATION_RANDOM_SEED: int = Field(default=42)

    HEALTH_TEMP_WARNING_C: float = Field(default=65.0)
    HEALTH_TEMP_CRITICAL_C: float = Field(default=80.0)
    HEALTH_VOLTAGE_NOMINAL: float = Field(default=400.0, gt=0)
    HEALTH_VOLTAGE_WARNING_DEVIATION: float = Field(default=0.1, gt=0)
    HEALTH_VOLTAGE_CRITICAL_DEVIATION: float = Field(default=0.2, gt=0)
    HEALTH_HEARTBEAT_TIMEOUT_SECONDS: int = Field(default=90, ge=5, le=86400)
    HEALTH_POWER_WARNING_FLUCTUATION_PERCENT: float = Field(default=0.2, gt=0)
    HEALTH_POWER_CRITICAL_FLUCTUATION_PERCENT: float = Field(default=0.35, gt=0)

    AI_MODEL_CONTAMINATION: float = Field(default=0.08, gt=0, lt=0.5)
    AI_MODEL_ESTIMATORS: int = Field(default=120, ge=10, le=500)
    AI_MODEL_RANDOM_STATE: int = Field(default=42)
    AI_MIN_TRAINING_ROWS: int = Field(default=50, ge=20)
    AI_FAULT_CLEARANCE_READINGS: int = Field(default=3, ge=2, le=20)

    RECOVERY_MAX_RETRIES: int = Field(default=3, ge=1, le=10)
    RECOVERY_TIMEOUT_SECONDS: int = Field(default=30, ge=1, le=600)
    RECOVERY_AUTO_TRIGGER_ENABLED: bool = True

    ANALYTICS_TELEMETRY_STALE_SECONDS: int = Field(default=120, ge=10, le=86400)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @property
    def cors_origins(self) -> list[str]:
        """Return normalized CORS origins from CSV or JSON-like string format."""
        raw_value = self.BACKEND_CORS_ORIGINS.strip()
        if not raw_value:
            return []

        if raw_value.startswith("[") and raw_value.endswith("]"):
            raw_value = raw_value[1:-1]

        return [origin.strip().strip('"').strip("'") for origin in raw_value.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached settings instance for the application."""
    return Settings()


def configure_logging(level: str) -> None:
    """Configure structured logging for the application process."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        force=True,
    )
