"""Exchange adapters with a strict Demo-only account boundary."""
from autotrader.exchanges.ccxt_base import DemoCredentials
from autotrader.exchanges.binance import BinanceFuturesDemoAdapter, BinanceSpotDemoAdapter
from autotrader.exchanges.bybit import BybitDerivativesDemoAdapter, BybitSpotDemoAdapter
from autotrader.exchanges.okx import OKXDerivativesDemoAdapter, OKXSpotDemoAdapter

__all__ = [
    "BinanceFuturesDemoAdapter",
    "BinanceSpotDemoAdapter",
    "BybitDerivativesDemoAdapter",
    "BybitSpotDemoAdapter",
    "DemoCredentials",
    "OKXDerivativesDemoAdapter",
    "OKXSpotDemoAdapter",
]
