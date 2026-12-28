"""Bybit Demo adapters backed by CCXT's maintained exchange implementation."""
from __future__ import annotations

from autotrader.exchanges.ccxt_base import ReadOnlyDemoCCXTAdapter


class BybitDemoAdapter(ReadOnlyDemoCCXTAdapter):
    exchange_id = "bybit"
    demo_switch = "enable_demo_trading"


class BybitSpotDemoAdapter(BybitDemoAdapter):
    def __init__(self, **kwargs):
        super().__init__(market_type="spot", **kwargs)

    async def fetch_open_orders(self, symbol: str | None = None):
        """Include Bybit's separate Spot TP/SL OCO orders in recovery snapshots."""
        regular = await super().fetch_open_orders(symbol)
        tpsl_orders = await self.exchange.fetch_open_orders(
            symbol,
            None,
            None,
            {"orderFilter": "tpslOrder"},
        )
        oco_orders = await self.exchange.fetch_open_orders(
            symbol,
            None,
            None,
            {"orderFilter": "OcoOrder"},
        )
        by_id = {str(order.get("id")): dict(order) for order in regular}
        by_id.update({str(order.get("id")): dict(order) for order in tpsl_orders})
        by_id.update({str(order.get("id")): dict(order) for order in oco_orders})
        return tuple(by_id.values())


class BybitDerivativesDemoAdapter(BybitDemoAdapter):
    def __init__(self, *, market_type: str = "swap", **kwargs):
        if market_type not in {"swap", "future"}:
            raise ValueError("Bybit derivatives market_type must be swap or future")
        super().__init__(market_type=market_type, **kwargs)
