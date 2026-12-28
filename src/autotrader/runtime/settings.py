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
    trading_poll_interval_seconds: int = 30
    max_trading_symbols: int = 10
    demo_trading_enabled: bool = True
    max_order_notional_usdt: int = 10
    demo_trading_symbols: tuple[str, ...] = ("BTC/USDT",)

    @classmethod
    def from_env(cls) -> RuntimeSettings:
        database_url = os.environ.get("DATABASE_URL", "").strip()
        api_token = os.environ.get("ENGINE_API_TOKEN", "")
        mode = os.environ.get("TRADING_MODE", "demo").strip().lower()
        api_key = os.environ.get("BYBIT_DEMO_API_KEY") or None
        api_secret = os.environ.get("BYBIT_DEMO_API_SECRET") or None
        interval_raw = os.environ.get("ENGINE_MONITOR_INTERVAL_SECONDS", "600")
        poll_raw = os.environ.get("TRADING_POLL_INTERVAL_SECONDS", "30")
        max_symbols_raw = os.environ.get("DEMO_TRADING_MAX_SYMBOLS", "10")
        trading_enabled_raw = os.environ.get("DEMO_TRADING_ENABLED", "true").strip().lower()
        notional_raw = os.environ.get("DEMO_TRADING_MAX_ORDER_NOTIONAL_USDT", "10")
        demo_symbols_raw = os.environ.get("DEMO_TRADING_SYMBOLS", "BTC/USDT")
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
        try:
            poll_interval = int(poll_raw)
            max_symbols = int(max_symbols_raw)
            max_order_notional = int(notional_raw)
        except ValueError as error:
            raise ValueError("trading poll interval and max symbols must be integers") from error
        if not 10 <= poll_interval <= 120:
            raise ValueError("TRADING_POLL_INTERVAL_SECONDS must be between 10 and 120")
        if not 1 <= max_symbols <= 25:
            raise ValueError("DEMO_TRADING_MAX_SYMBOLS must be between 1 and 25")
        if not 5 <= max_order_notional <= 10:
            raise ValueError("DEMO_TRADING_MAX_ORDER_NOTIONAL_USDT must be between 5 and 10")
        demo_symbols = tuple(dict.fromkeys(item.strip().upper() for item in demo_symbols_raw.split(",") if item.strip()))
        if not demo_symbols or any("/" not in item or not item.endswith("/USDT") for item in demo_symbols):
            raise ValueError("DEMO_TRADING_SYMBOLS must be comma-separated CCXT USDT spot symbols")
        if trading_enabled_raw not in {"true", "false"}:
            raise ValueError("DEMO_TRADING_ENABLED must be true or false")
        return cls(
            database_url=normalize_database_url(database_url),
            api_token=api_token,
            bybit_demo_api_key=api_key,
            bybit_demo_api_secret=api_secret,
            monitor_interval_seconds=interval,
            trading_poll_interval_seconds=poll_interval,
            max_trading_symbols=max_symbols,
            demo_trading_enabled=trading_enabled_raw == "true",
            max_order_notional_usdt=max_order_notional,
            demo_trading_symbols=demo_symbols,
        )


def normalize_database_url(value: str) -> str:
    """Use psycopg 3 explicitly for Render's PostgreSQL connection URLs."""
    if value.startswith("postgres://"):
        return "postgresql+psycopg://" + value.removeprefix("postgres://")
    if value.startswith("postgresql://"):
        return "postgresql+psycopg://" + value.removeprefix("postgresql://")
    return value
