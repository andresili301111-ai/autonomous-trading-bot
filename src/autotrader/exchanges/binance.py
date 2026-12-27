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
    """USD-M perpetual/futures adapter; COIN-M is a separate venue class in CCXT."""

    def __init__(self, **kwargs):
        super().__init__(market_type="future", **kwargs)
