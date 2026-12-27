"""Async exchange market discovery and liquidity/market-quality filtering.

The scanner consumes CCXT-shaped public market data only. It never submits
orders or requests private account information.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True, slots=True)
class MarketCandidate:
    exchange: str
    symbol: str
    market_type: str
    base: str
    quote: str
    active: bool
    bid: Decimal | None
    ask: Decimal | None
    last: Decimal | None
    quote_volume: Decimal | None
    spread_pct: Decimal | None
    min_amount: Decimal | None
    min_cost: Decimal | None
    amount_precision: int | None
    price_precision: int | None
    linear: bool | None = None
    inverse: bool | None = None


@dataclass(frozen=True, slots=True)
class UniverseFilters:
    market_types: tuple[str, ...] = ("spot", "swap", "future")
    quote_currencies: tuple[str, ...] = ()
    min_quote_volume: Decimal = Decimal(0)
    max_spread_pct: Decimal | None = None
    active_only: bool = True
    # Requires ticker bid/ask fields; this does not fetch a depth order book.
    require_bid_ask: bool = False

    def __post_init__(self) -> None:
        allowed = {"spot", "swap", "future"}
        if not self.market_types or not set(self.market_types).issubset(allowed):
            raise ValueError("market_types must contain spot, swap and/or future")
        if self.min_quote_volume < 0:
            raise ValueError("min_quote_volume cannot be negative")
        if self.max_spread_pct is not None and self.max_spread_pct < 0:
            raise ValueError("max_spread_pct cannot be negative")


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return result if result.is_finite() else None


def _precision(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    number = _decimal(value)
    if number is None or number <= 0:
        return None
    normalized = number.normalize()
    return max(0, -normalized.as_tuple().exponent)


class MarketUniverseScanner:
    """Discovers all eligible instruments exposed by one CCXT exchange."""

    def __init__(self, exchange: Any, *, exchange_id: str | None = None,
                 concurrency: int = 8) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be positive")
        self.exchange = exchange
        self.exchange_id = exchange_id or getattr(exchange, "id", "unknown")
        self._semaphore = asyncio.Semaphore(concurrency)

    async def _fetch_tickers(self, symbols: Sequence[str]) -> Mapping[str, Any]:
        fetch_all = getattr(self.exchange, "fetch_tickers", None)
        if callable(fetch_all):
            # CCXT accepts an optional symbol list. Do not mask TypeError raised inside the adapter.
            return await fetch_all(list(symbols))
        fetch_one = getattr(self.exchange, "fetch_ticker", None)
        if not callable(fetch_one):
            return {}

        async def one(symbol: str) -> tuple[str, Any]:
            async with self._semaphore:
                return symbol, await fetch_one(symbol)

        return dict(await asyncio.gather(*(one(symbol) for symbol in symbols)))

    async def scan(self, filters: UniverseFilters = UniverseFilters()) -> tuple[MarketCandidate, ...]:
        markets = await self.exchange.load_markets()
        selected: dict[str, Mapping[str, Any]] = {}
        for symbol, market in markets.items():
            if filters.active_only and market.get("active") is False:
                continue
            if not any(bool(market.get(kind)) for kind in filters.market_types):
                continue
            quote = str(market.get("quote") or "")
            if filters.quote_currencies and quote not in filters.quote_currencies:
                continue
            selected[symbol] = market

        if not selected:
            return ()
        tickers = await self._fetch_tickers(tuple(selected))
        candidates: list[MarketCandidate] = []
        for symbol, market in selected.items():
            ticker = tickers.get(symbol) or {}
            bid, ask = _decimal(ticker.get("bid")), _decimal(ticker.get("ask"))
            last = _decimal(ticker.get("last"))
            quote_volume = _decimal(ticker.get("quoteVolume"))
            if quote_volume is None:
                base_volume = _decimal(ticker.get("baseVolume"))
                if base_volume is not None and last is not None:
                    quote_volume = base_volume * last
            spread = None
            if bid is not None and ask is not None and bid > 0 and ask >= bid:
                mid = (bid + ask) / Decimal(2)
                spread = ((ask - bid) / mid) * Decimal(100)
            if quote_volume is None or quote_volume < filters.min_quote_volume:
                continue
            if (filters.max_spread_pct is not None
                    and (spread is None or spread > filters.max_spread_pct)):
                continue
            if filters.require_bid_ask and (bid is None or ask is None):
                continue
            limits = market.get("limits") or {}
            amount_limits = limits.get("amount") or {}
            cost_limits = limits.get("cost") or {}
            precision = market.get("precision") or {}
            candidates.append(MarketCandidate(
                exchange=self.exchange_id, symbol=symbol,
                market_type=next(kind for kind in filters.market_types if market.get(kind)),
                base=str(market.get("base") or ""), quote=str(market.get("quote") or ""),
                active=market.get("active") is not False, bid=bid, ask=ask, last=last,
                quote_volume=quote_volume, spread_pct=spread,
                min_amount=_decimal(amount_limits.get("min")),
                min_cost=_decimal(cost_limits.get("min")),
                amount_precision=_precision(precision.get("amount")),
                price_precision=_precision(precision.get("price")),
                linear=market.get("linear"), inverse=market.get("inverse"),
            ))
        return tuple(sorted(candidates, key=lambda item: (
            -(item.quote_volume or Decimal(0)), item.symbol
        )))

    async def close(self) -> None:
        close = getattr(self.exchange, "close", None)
        if callable(close):
            await close()
