"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv


load_dotenv()


def _env_bool(name: str, default: bool) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default

    return raw_value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None or raw_value.strip() == "":
        return default

    return int(raw_value)


def _optional_env(name: str) -> str | None:
    raw_value = os.getenv(name)
    if raw_value is None:
        return None

    stripped = raw_value.strip()
    return stripped or None


def _storage_backend() -> str:
    backend = os.getenv("STORAGE_BACKEND", "sql").strip().lower()
    if backend not in {"sql", "firestore"}:
        raise ValueError("STORAGE_BACKEND must be either 'sql' or 'firestore'")

    return backend


@dataclass(frozen=True)
class Settings:
    app_name: str
    storage_backend: str
    database_url: str
    firestore_project_id: str | None
    require_api_key: bool
    meter_api_key: str
    date_fallback_format: str
    time_fallback_format: str
    max_request_body_bytes: int
    max_logged_body_chars: int


@lru_cache
def get_settings() -> Settings:
    return Settings(
        app_name=os.getenv("APP_NAME", "enertrak-meter-api"),
        storage_backend=_storage_backend(),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./enertrak_demo.db"),
        firestore_project_id=_optional_env("FIRESTORE_PROJECT_ID"),
        require_api_key=_env_bool("REQUIRE_API_KEY", False),
        meter_api_key=os.getenv("METER_API_KEY", "change-me"),
        date_fallback_format=os.getenv("DATE_FALLBACK_FORMAT", "M/D/YYYY"),
        time_fallback_format=os.getenv("TIME_FALLBACK_FORMAT", "%H:%M"),
        max_request_body_bytes=_env_int("MAX_REQUEST_BODY_BYTES", 1_048_576),
        max_logged_body_chars=_env_int("MAX_LOGGED_BODY_CHARS", 65_536),
    )
