"""Binance Demo adapters backed by CCXT's maintained exchange implementation."""
from __future__ import annotations

from autotrader.exchanges.ccxt_base import ReadOnlyDemoCCXTAdapter


class BinanceDemoAdapter(ReadOnlyDemoCCXTAdapter):
    exchange_id = "binance"
    demo_switch = "enable_demo_trading"


class BinanceSpotDemoAdapter(BinanceDemoAdapter):
    def __init__(self, **kwargs):
        super().__init__(market_type="spot", **kwargs)


class BinanceFuturesDemoAdapter(BinanceDemoAdapter):
    """USD-M perpetual and delivery markets use CCXT's future product selector."""

    def __init__(self, *, market_type: str = "future", **kwargs):
        if market_type not in {"swap", "future"}:
            raise ValueError("Binance derivatives market_type must be future")
        super().__init__(market_type=market_type, **kwargs)
