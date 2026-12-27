"""Public Binance spot OHLCV ingestion for Cloudflare Python Workers.

This adapter reads public market data only. It has no exchange credentials and
cannot submit orders.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from autotrader.contracts import Bar

BASE_URL = "https://api.binance.com/api/v3/klines"
_ALLOWED_INTERVALS = frozenset({
    "1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h",
    "6h", "8h", "12h", "1d", "3d", "1w", "1M",
})


async def fetch_binance_klines(
    symbol: str,
    interval: str = "1m",
    limit: int = 100,
    *,
    fetcher: Any = None,
    closed_only: bool = True,
) -> tuple[Bar, ...]:
    """Fetch and normalize public Binance spot candles.

    A fetcher can be injected in tests. In Workers, Pyodide's pyfetch uses the
    Worker's outbound fetch implementation. By default, the currently forming
    candle is excluded so paper decisions use only completed candles.
    """
    if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9]{5,20}", symbol):
        raise ValueError("symbol must be an uppercase alphanumeric spot symbol")
    if interval not in _ALLOWED_INTERVALS:
        raise ValueError("unsupported Binance kline interval")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer between 1 and 1000")

    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    url = f"{BASE_URL}?symbol={symbol}&interval={interval}&limit={limit}"
    response = await fetcher(url)
    if not response.ok:
        raise RuntimeError(f"market data provider returned HTTP {response.status}")
    payload = await response.json()
    if hasattr(payload, "to_py"):
        payload = payload.to_py()
    if not isinstance(payload, list):
        raise ValueError("market data provider returned an invalid payload")

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    bars: list[Bar] = []
    for index, row in enumerate(payload):
        if not isinstance(row, (list, tuple)) or len(row) < 7:
            raise ValueError(f"market data candle {index} has an invalid shape")
        if closed_only and int(row[6]) >= now_ms:
            continue
        timestamp = datetime.fromtimestamp(int(row[0]) / 1000, tz=timezone.utc)
        try:
            bar = Bar(
                symbol=symbol,
                timestamp=timestamp,
                open=Decimal(str(row[1])),
                high=Decimal(str(row[2])),
                low=Decimal(str(row[3])),
                close=Decimal(str(row[4])),
                volume=Decimal(str(row[5])),
            )
        except Exception as error:
            raise ValueError(f"market data candle {index} is invalid: {error}") from error
        bars.append(bar)

    if not bars:
        raise ValueError("market data provider returned no closed candles")
    if any(bars[i].timestamp >= bars[i + 1].timestamp for i in range(len(bars) - 1)):
        raise ValueError("market data candles are not strictly chronological")
    return tuple(bars)
