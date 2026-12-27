"""Strict environment configuration for the hosted engine runtime."""
from __future__ import annotations

from dataclasses import dataclass
import os

from dotenv import load_dotenv

# Load host-local secrets without overriding variables provided by the host.
load_dotenv(override=False)


@dataclass(frozen=True, slots=True)
class RuntimeSettings:
    database_url: str
    api_token: str
    bybit_demo_api_key: str | None
    bybit_demo_api_secret: str | None
    monitor_interval_seconds: int = 600

    @classmethod
    def from_env(cls) -> RuntimeSettings:
        database_url = os.environ.get("DATABASE_URL", "").strip()
        api_token = os.environ.get("ENGINE_API_TOKEN", "")
        mode = os.environ.get("TRADING_MODE", "demo").strip().lower()
        api_key = os.environ.get("BYBIT_DEMO_API_KEY") or None
        api_secret = os.environ.get("BYBIT_DEMO_API_SECRET") or None
        interval_raw = os.environ.get("ENGINE_MONITOR_INTERVAL_SECONDS", "600")
        if not database_url:
            raise ValueError("DATABASE_URL is required")
        if len(api_token) < 32:
            raise ValueError("ENGINE_API_TOKEN must contain at least 32 characters")
        if mode != "demo":
            raise ValueError("This runtime only supports TRADING_MODE=demo")
        if bool(api_key) != bool(api_secret):
            raise ValueError("Both Bybit Demo API key and secret must be configured together")
        try:
            interval = int(interval_raw)
        except ValueError as error:
            raise ValueError("ENGINE_MONITOR_INTERVAL_SECONDS must be an integer") from error
        if not 540 <= interval <= 840:
            raise ValueError("monitor interval must be between 540 and 840 seconds")
        return cls(
            database_url=normalize_database_url(database_url),
            api_token=api_token,
            bybit_demo_api_key=api_key,
            bybit_demo_api_secret=api_secret,
            monitor_interval_seconds=interval,
        )


def normalize_database_url(value: str) -> str:
    """Use psycopg 3 explicitly for Render's PostgreSQL connection URLs."""
    if value.startswith("postgres://"):
        return "postgresql+psycopg://" + value.removeprefix("postgres://")
    if value.startswith("postgresql://"):
        return "postgresql+psycopg://" + value.removeprefix("postgresql://")
    return value
