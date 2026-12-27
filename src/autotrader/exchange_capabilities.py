"""Read-only exchange capability discovery and safe test-environment setup.

This module never submits orders and deliberately has no LIVE environment mode.
It exposes the capabilities advertised by the installed CCXT exchange class;
venue-specific order support must still be verified against official docs and
Demo contract tests before execution is implemented.
"""
from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from enum import Enum
from collections.abc import Callable, Mapping
from typing import Any


class TradingEnvironment(str, Enum):
    """Non-production environments supported by the adapter bootstrap."""

    TESTNET = "testnet"
    DEMO = "demo"


@dataclass(frozen=True, slots=True)
class ExchangeCapabilities:
    """A snapshot of CCXT-advertised capabilities, not a guarantee of availability."""

    exchange_id: str
    market_type: str
    environment: TradingEnvironment
    has: Mapping[str, bool | str | None]
    create_order_features: Mapping[str, Any] | None

    def supports(self, operation: str) -> bool | str | None:
        """Return CCXT's exact support marker (True, False, 'emulated', or None)."""
        return self.has.get(operation)


def create_test_client(
    exchange_id: str,
    *,
    market_type: str = "spot",
    environment: TradingEnvironment = TradingEnvironment.DEMO,
    exchange_config: Mapping[str, Any] | None = None,
    exchange_factory: Callable[..., Any] | None = None,
) -> Any:
    """Create a public CCXT client and switch it to TESTNET or DEMO immediately.

    Credentials are intentionally not accepted by this bootstrap. A later
    authenticated Demo adapter must have a separate, explicit secret boundary.
    """
    if market_type not in {"spot", "swap", "future"}:
        raise ValueError("market_type must be spot, swap, or future")
    if not isinstance(environment, TradingEnvironment):
        raise TypeError("environment must be a TradingEnvironment value")

    config = dict(exchange_config or {})
    forbidden = {"apiKey", "secret", "password", "uid", "privateKey"}
    if forbidden.intersection(config):
        raise ValueError("credentials are not accepted by the public capability client")
    config.setdefault("enableRateLimit", True)
    options = dict(config.get("options") or {})
    options["defaultType"] = market_type
    config["options"] = options

    if exchange_factory is None:
        try:
            import ccxt
        except ImportError as error:
            raise RuntimeError(
                'CCXT is optional; install with pip install -e ".[exchange-data]"'
            ) from error
        exchange_factory = getattr(ccxt, exchange_id, None)
        if exchange_factory is None:
            raise ValueError(f"unknown CCXT exchange: {exchange_id}")

    exchange = exchange_factory(config)
    try:
        if environment is TradingEnvironment.TESTNET:
            switch = getattr(exchange, "set_sandbox_mode", None)
        else:
            # CCXT distinguishes venue Demo trading from generic testnet mode.
            switch = getattr(exchange, "enable_demo_trading", None)
        if not callable(switch):
            raise NotImplementedError(
                f"{exchange_id} does not expose {environment.value} mode in this CCXT build"
            )
        switch(True)
        return exchange
    except Exception:
        close = getattr(exchange, "close", None)
        if callable(close):
            with suppress(Exception):
                close()
        raise


def inspect_capabilities(
    exchange: Any,
    *,
    exchange_id: str,
    market_type: str,
    environment: TradingEnvironment,
) -> ExchangeCapabilities:
    """Read CCXT's capability flags without making any private or trading request."""
    if market_type not in {"spot", "swap", "future"}:
        raise ValueError("market_type must be spot, swap, or future")
    if not isinstance(environment, TradingEnvironment):
        raise TypeError("environment must be a TradingEnvironment value")

    raw_has = getattr(exchange, "has", {}) or {}
    operations = (
        "fetchOHLCV",
        "fetchOrderBook",
        "fetchBalance",
        "fetchPositions",
        "fetchOpenOrders",
        "createOrder",
        "cancelOrder",
        "watchOHLCV",
        "watchOrderBook",
        "watchOrders",
        "watchPositions",
    )
    has = {name: raw_has.get(name) for name in operations}

    raw_features = getattr(exchange, "features", {}) or {}
    market_features = raw_features.get(market_type)
    if market_type in {"swap", "future"} and isinstance(market_features, Mapping):
        # Linear/inverse derivatives have different order capabilities.
        order_features = {
            key: value
            for key, value in market_features.items()
            if key in {"createOrder", "createOrders", "editOrder", "cancelOrder"}
        }
        if not order_features:
            order_features = dict(market_features)
    elif isinstance(market_features, Mapping):
        order_features = {
            key: value
            for key, value in market_features.items()
            if key in {"createOrder", "createOrders", "editOrder", "cancelOrder"}
        }
    else:
        order_features = None

    return ExchangeCapabilities(
        exchange_id=exchange_id,
        market_type=market_type,
        environment=environment,
        has=has,
        create_order_features=order_features or None,
    )
