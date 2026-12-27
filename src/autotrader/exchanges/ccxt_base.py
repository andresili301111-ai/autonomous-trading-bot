"""Read-only CCXT adapter base for explicitly selected Demo environments.

No order submission, cancellation, transfers or withdrawals are exposed here.
Private account reads are allowed only after a Demo environment is configured.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from decimal import Decimal
from collections.abc import Mapping
from typing import Any

from autotrader.engine.signals import AccountMode


@dataclass(frozen=True, slots=True)
class DemoCredentials:
    api_key: str
    secret: str
    password: str | None = None

    @classmethod
    def from_env(cls, prefix: str) -> DemoCredentials:
        """Load a Demo keypair without logging or persisting its values."""
        if not prefix or not prefix.replace("_", "").isalnum():
            raise ValueError("credential environment prefix must be alphanumeric")
        api_key = os.environ.get(f"{prefix}_API_KEY")
        secret = os.environ.get(f"{prefix}_API_SECRET")
        passphrase = os.environ.get(f"{prefix}_API_PASSPHRASE")
        if not api_key or not secret:
            raise ValueError(f"missing {prefix}_API_KEY or {prefix}_API_SECRET")
        return cls(api_key=api_key, secret=secret, password=passphrase)

    def __post_init__(self) -> None:
        if not self.api_key or not self.secret:
            raise ValueError("Demo API key and secret are required")
        if not isinstance(self.api_key, str) or not isinstance(self.secret, str):
            raise TypeError("Demo credentials must be strings")


class ReadOnlyDemoCCXTAdapter:
    """Common read-only adapter. Subclasses define venue-specific Demo switching."""

    exchange_id = ""
    demo_switch = ""
    requires_password = False

    def __init__(
        self,
        *,
        market_type: str,
        credentials: DemoCredentials | None = None,
        exchange: Any | None = None,
    ) -> None:
        if market_type not in {"spot", "swap", "future"}:
            raise ValueError("market_type must be spot, swap or future")
        if credentials is not None and self.requires_password and not credentials.password:
            raise ValueError(f"{self.exchange_id} Demo API requires an API passphrase")
        self.market_type = market_type
        self.account_mode = AccountMode.DEMO
        self._authenticated = credentials is not None
        if exchange is None:
            try:
                import ccxt.pro as ccxt
            except ImportError as error:
                raise RuntimeError('Install with pip install -e ".[exchange-data]"') from error
            config: dict[str, Any] = {
                "enableRateLimit": True,
                "options": {"defaultType": market_type},
            }
            if credentials is not None:
                config.update({"apiKey": credentials.api_key, "secret": credentials.secret})
                if credentials.password is not None:
                    config["password"] = credentials.password
            factory = getattr(ccxt, self.exchange_id, None)
            if factory is None:
                raise ValueError(f"CCXT does not provide {self.exchange_id}")
            exchange = factory(config)
        self.exchange = exchange
        self._configure_demo()

    def _configure_demo(self) -> None:
        switch = getattr(self.exchange, self.demo_switch, None)
        if not callable(switch):
            raise NotImplementedError(
                f"{self.exchange_id} CCXT build does not expose {self.demo_switch}"
            )
        # CCXT environment switch must be the first exchange API configuration call.
        switch(True)

    def _require_auth(self) -> None:
        if not self._authenticated:
            raise PermissionError("Demo credentials are required for private account reads")

    async def fetch_markets(self) -> tuple[Mapping[str, Any], ...]:
        markets = await self.exchange.load_markets()
        return tuple(
            self._market_record(symbol, market)
            for symbol, market in sorted(markets.items())
            if market.get(self.market_type)
        )

    @staticmethod
    def _decimal_limit(value: Any, field: str) -> str | None:
        """Normalize CCXT numeric metadata before it reaches Decimal-only risk checks."""
        if value is None:
            return None
        if isinstance(value, bool):
            raise TypeError(f"{field} must be a numeric market limit")
        try:
            normalized = Decimal(str(value))
        except (ValueError, TypeError, ArithmeticError) as error:
            raise ValueError(f"{field} is not a valid decimal market limit") from error
        if not normalized.is_finite() or normalized < 0:
            raise ValueError(f"{field} must be finite and non-negative")
        # A zero limit is not a usable positive bound; represent it as unknown
        # so the fail-closed validator will not mistake it for a real minimum.
        if normalized == 0:
            return None
        return format(normalized, "f")

    @classmethod
    def _market_record(cls, symbol: str, market: Mapping[str, Any]) -> Mapping[str, Any]:
        limits = market.get("limits") or {}
        precision = market.get("precision") or {}
        amount_limits = limits.get("amount") or {}
        cost_limits = limits.get("cost") or {}
        price_limits = limits.get("price") or {}
        normalized_limits = {
            "amount": {
                key: cls._decimal_limit(value, f"limits.amount.{key}")
                for key, value in amount_limits.items()
            },
            "cost": {
                key: cls._decimal_limit(value, f"limits.cost.{key}")
                for key, value in cost_limits.items()
            },
            "price": {
                key: cls._decimal_limit(value, f"limits.price.{key}")
                for key, value in price_limits.items()
            },
        }
        contract_size = cls._decimal_limit(market.get("contractSize"), "contractSize")
        return {
            "symbol": symbol,
            "id": market.get("id"),
            "base": market.get("base"),
            "quote": market.get("quote"),
            "type": market.get("type"),
            "spot": market.get("spot", False),
            "swap": market.get("swap", False),
            "future": market.get("future", False),
            "linear": market.get("linear"),
            "inverse": market.get("inverse"),
            "active": market.get("active"),
            "precision": dict(precision),
            "limits": normalized_limits,
            "contractSize": contract_size,
        }

    async def fetch_balances(self) -> Mapping[str, Decimal]:
        self._require_auth()
        result = await self.exchange.fetch_balance()
        totals = result.get("total") or {}
        return {
            currency: Decimal(str(amount))
            for currency, amount in totals.items()
            if amount is not None
        }

    async def fetch_positions(self) -> tuple[Mapping[str, Any], ...]:
        self._require_auth()
        if self.market_type == "spot":
            return ()
        method = getattr(self.exchange, "fetch_positions", None)
        if not callable(method):
            raise NotImplementedError("This CCXT adapter does not support fetch_positions")
        rows = await method()
        return tuple(dict(row) for row in rows)

    async def fetch_open_orders(self, symbol: str | None = None) -> tuple[Mapping[str, Any], ...]:
        self._require_auth()
        rows = await self.exchange.fetch_open_orders(symbol)
        return tuple(dict(row) for row in rows)

    def order_capabilities(self) -> Mapping[str, Any]:
        """Return CCXT metadata without claiming that a Demo account accepts an order."""
        has = getattr(self.exchange, "has", {}) or {}
        features = getattr(self.exchange, "features", {}) or {}
        market_features = features.get(self.market_type) or {}
        create_features = (
            market_features.get("createOrder", {})
            if isinstance(market_features, Mapping) else {}
        )
        order_types = (
            tuple(sorted(str(kind) for kind, enabled in create_features.items() if enabled is not False))
            if isinstance(create_features, Mapping) else ()
        )
        return {
            "market_type": self.market_type,
            "create_order": has.get("createOrder"),
            "cancel_order": has.get("cancelOrder"),
            "fetch_open_orders": has.get("fetchOpenOrders"),
            "order_types": order_types,
            "features": dict(market_features) if isinstance(market_features, Mapping) else {},
            "verified_on_demo": False,
        }

    async def fetch_ticker(self, symbol: str) -> Mapping[str, Any]:
        return await self.exchange.fetch_ticker(symbol)

    async def fetch_order_book(self, symbol: str, limit: int | None = None) -> Mapping[str, Any]:
        return await self.exchange.fetch_order_book(symbol, limit)

    async def fetch_ohlcv(self, symbol: str, timeframe: str, *, limit: int = 500):
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        return await self.exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)

    async def watch_ticker(self, symbol: str) -> Mapping[str, Any]:
        method = getattr(self.exchange, "watch_ticker", None)
        if not callable(method):
            raise NotImplementedError("CCXT WebSocket ticker stream is unavailable")
        return await method(symbol)

    async def watch_order_book(self, symbol: str, limit: int | None = None):
        method = getattr(self.exchange, "watch_order_book", None)
        if not callable(method):
            raise NotImplementedError("CCXT WebSocket order-book stream is unavailable")
        return await method(symbol, limit)

    async def close(self) -> None:
        close = getattr(self.exchange, "close", None)
        if callable(close):
            await close()
