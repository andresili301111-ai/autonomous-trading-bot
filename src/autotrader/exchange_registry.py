"""Multi-exchange registry and multi-timeframe market-data fan-out."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from collections.abc import Mapping, Sequence
from typing import Any

from autotrader.market_universe import MarketUniverseScanner, UniverseFilters


class ExchangeRegistry:
    """Owns explicitly configured public market-data clients."""

    def __init__(self) -> None:
        self._exchanges: dict[tuple[str, str], Any] = {}

    def register(self, exchange_id: str, market_type: str, adapter: Any) -> None:
        if market_type not in {"spot", "swap", "future"}:
            raise ValueError("market_type must be spot, swap or future")
        key = (exchange_id, market_type)
        if key in self._exchanges:
            raise ValueError(f"exchange adapter already registered: {key}")
        self._exchanges[key] = adapter

    def get(self, exchange_id: str, market_type: str) -> Any:
        try:
            return self._exchanges[(exchange_id, market_type)]
        except KeyError as error:
            raise LookupError(f"no adapter registered for {exchange_id}/{market_type}") from error

    async def scan_all(self, filters: UniverseFilters | None = None) -> Mapping[str, tuple]:
        filters = filters or UniverseFilters()
        async def scan(key: tuple[str, str], adapter: Any):
            exchange_id, market_type = key
            # Each adapter is bound to exactly one market type. Passing the full
            # multi-type filter could classify a swap market as Spot (or vice versa).
            scoped_filters = replace(filters, market_types=(market_type,))
            scanner = MarketUniverseScanner(adapter, exchange_id=exchange_id)
            return f"{exchange_id}:{market_type}", await scanner.scan(scoped_filters)
        results = await asyncio.gather(*(
            scan(key, adapter) for key, adapter in self._exchanges.items()
            if key[1] in filters.market_types
        ))
        return dict(results)

    async def fetch_timeframes(self, exchange_id: str, market_type: str, symbol: str,
                               timeframes: Sequence[str], *, limit: int = 500) -> Mapping[str, tuple]:
        if not timeframes or len(set(timeframes)) != len(timeframes):
            raise ValueError("timeframes must be non-empty and unique")
        adapter = self.get(exchange_id, market_type)
        method = getattr(adapter, "fetch_ohlcv", None)
        if not callable(method):
            raise NotImplementedError("adapter does not implement fetch_ohlcv")
        async def one(timeframe: str):
            return timeframe, await method(symbol, timeframe, limit=limit)
        return dict(await asyncio.gather(*(one(tf) for tf in timeframes)))

    async def close(self) -> None:
        await asyncio.gather(*(
            adapter.close() for adapter in self._exchanges.values()
            if callable(getattr(adapter, "close", None))
        ), return_exceptions=False)
        self._exchanges.clear()
