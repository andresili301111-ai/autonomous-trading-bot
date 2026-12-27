"""Fail-closed Demo account recovery and reconciliation helpers."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from autotrader.engine.signals import AccountMode


class BybitDemoReadAdapter:
    """Minimal authenticated, read-only CCXT adapter pinned to Bybit Demo Spot."""
    account_mode = AccountMode.DEMO
    exchange_id = "bybit"
    market_type = "spot"

    def __init__(self, exchange: Any) -> None:
        self.exchange = exchange
        self._authenticated = True

    def _require_auth(self) -> None:
        if not self._authenticated:
            raise PermissionError("Bybit Demo credentials are required")

    async def fetch_markets(self) -> tuple[Mapping[str, Any], ...]:
        markets = await self.exchange.load_markets()
        return tuple(
            {"symbol": symbol, **dict(market)}
            for symbol, market in markets.items()
            if market.get("spot") is True
        )

    async def fetch_balances(self) -> Mapping[str, Any]:
        self._require_auth()
        result = await self.exchange.fetch_balance()
        totals = result.get("total") or {}
        return {str(currency): amount for currency, amount in totals.items() if amount is not None}

    async def fetch_open_orders(self, symbol: str | None = None) -> tuple[Mapping[str, Any], ...]:
        self._require_auth()
        return tuple(dict(row) for row in await self.exchange.fetch_open_orders(symbol))

    async def fetch_positions(self) -> tuple[Mapping[str, Any], ...]:
        # Spot inventory is not misrepresented as derivatives positions.
        self._require_auth()
        return ()


def recovery_is_safe(report: Mapping[str, Any]) -> bool:
    """Only a venue report proving complete current and historical coverage may release a hold."""
    return (
        report.get("complete") is True
        and report.get("history_complete") is True
        and report.get("unresolved_local_orders", 0) == 0
    )


def summarize_recovery_report(report: Mapping[str, Any]) -> dict[str, Any]:
    """Persist non-secret reconciliation facts, not raw exchange payloads."""
    return {
        "scope": str(report.get("scope", "unknown")),
        "complete": report.get("complete") is True,
        "history_complete": report.get("history_complete") is True,
        "balance_assets": len(report.get("balances", {})),
        "open_orders": len(report.get("open_orders", ())),
        "recent_fills": len(report.get("recent_fills", ())),
        "positions": len(report.get("positions", ())),
        "local_orders_checked": int(report.get("local_orders_checked", 0)),
        "unresolved_local_orders": int(report.get("unresolved_local_orders", 0)),
        "reason": str(report.get("reason", ""))[:500],
    }
