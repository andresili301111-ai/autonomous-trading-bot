"""Bybit Demo adapters backed by CCXT's maintained exchange implementation."""
from __future__ import annotations

from autotrader.exchanges.ccxt_base import ReadOnlyDemoCCXTAdapter


class BybitDemoAdapter(ReadOnlyDemoCCXTAdapter):
    exchange_id = "bybit"
    demo_switch = "enable_demo_trading"


class BybitSpotDemoAdapter(BybitDemoAdapter):
    def __init__(self, **kwargs):
        super().__init__(market_type="spot", **kwargs)


class BybitDerivativesDemoAdapter(BybitDemoAdapter):
    def __init__(self, *, market_type: str = "swap", **kwargs):
        if market_type not in {"swap", "future"}:
            raise ValueError("Bybit derivatives market_type must be swap or future")
        super().__init__(market_type=market_type, **kwargs)
