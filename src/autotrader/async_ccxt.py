"""Async CCXT public market-data adapter.

Uses CCXT's async_support package for REST. WebSocket streaming is enabled
only when the installed exchange exposes CCXT Pro watch_* methods; otherwise
the adapter fails explicitly rather than silently polling.
"""
from __future__ import annotations

import asyncio
import inspect
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from autotrader.contracts import Bar


class AsyncCCXTMarketDataProvider:
    def __init__(self, exchange_id: str, *, market_type: str = "spot",
                 sandbox: bool = False, exchange: Any | None = None) -> None:
        if market_type not in {"spot", "swap", "future"}:
            raise ValueError("market_type must be spot, swap, or future")
        if exchange is None:
            try:
                import ccxt.async_support as ccxt
            except ImportError as error:
                raise RuntimeError(
                    'Install CCXT with pip install -e ".[exchange-data]"'
                ) from error
            factory = getattr(ccxt, exchange_id, None)
            if factory is None:
                raise ValueError(f"unknown CCXT exchange: {exchange_id}")
            exchange = factory({
                "enableRateLimit": True,
                "options": {"defaultType": market_type},
            })
        self.exchange = exchange
        self.exchange_id = exchange_id
        self.market_type = market_type
        if sandbox:
            switch = getattr(exchange, "set_sandbox_mode", None)
            try:
                if not callable(switch):
                    raise NotImplementedError(
                        f"{exchange_id} has no CCXT sandbox switch"
                    )
                switch(True)
            except Exception:
                # The async client already exists; close it even though __init__ is sync.
                close = getattr(exchange, "close", None)
                if callable(close):
                    result = close()
                    if inspect.isawaitable(result):
                        try:
                            loop = asyncio.get_running_loop()
                        except RuntimeError:
                            asyncio.run(result)
                        else:
                            loop.create_task(result)
                raise

    async def load_markets(self) -> tuple[dict[str, Any], ...]:
        markets = await self.exchange.load_markets()
        return tuple(
            {"symbol": symbol, **market}
            for symbol, market in sorted(markets.items())
            if market.get(self.market_type) and market.get("active") is not False
        )

    async def fetch_tickers(self, symbols: list[str] | None = None) -> dict[str, Any]:
        method = getattr(self.exchange, "fetch_tickers", None)
        if not callable(method):
            raise NotImplementedError("exchange does not expose fetch_tickers")
        return await method(symbols) if symbols is not None else await method()

    async def fetch_ohlcv(self, symbol: str, timeframe: str, *,
                          since: int | None = None, limit: int = 500) -> tuple[Bar, ...]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        rows = await self.exchange.fetch_ohlcv(
            symbol, timeframe=timeframe, since=since, limit=limit
        )
        result = []
        for row in rows:
            if len(row) < 6:
                raise ValueError("exchange returned malformed OHLCV row")
            values = [Decimal(str(value)) for value in row[1:6]]
            result.append(Bar(
                symbol=symbol,
                timestamp=datetime.fromtimestamp(int(row[0]) / 1000, tz=timezone.utc),
                open=values[0], high=values[1], low=values[2],
                close=values[3], volume=values[4],
            ))
        return tuple(result)

    async def watch_ohlcv(self, symbol: str, timeframe: str) -> AsyncIterator[tuple[Bar, ...]]:
        method = getattr(self.exchange, "watch_ohlcv", None)
        if not callable(method):
            raise NotImplementedError(
                "WebSocket OHLCV is unavailable in this CCXT build; "
                "install a supported CCXT Pro build or a venue-specific adapter"
            )
        while True:
            rows = await method(symbol, timeframe)
            bars = []
            for row in rows:
                values = [Decimal(str(value)) for value in row[1:6]]
                bars.append(Bar(
                    symbol=symbol,
                    timestamp=datetime.fromtimestamp(int(row[0]) / 1000, tz=timezone.utc),
                    open=values[0], high=values[1], low=values[2],
                    close=values[3], volume=values[4],
                ))
            yield tuple(bars)

    async def close(self) -> None:
        close = getattr(self.exchange, "close", None)
        if callable(close):
            await close()
