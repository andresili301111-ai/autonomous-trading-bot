"""Venue-neutral market universe discovery with volume, spread and depth filters."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True, slots=True)
class MarketCandidate:
    exchange: str
    symbol: str
    market_type: str
    base: str
    quote: str
    active: bool | None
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
    bid_depth_quote: Decimal | None = None
    ask_depth_quote: Decimal | None = None


@dataclass(frozen=True, slots=True)
class UniverseFilters:
    market_types: tuple[str, ...] = ("spot", "swap", "future")
    quote_currencies: tuple[str, ...] = ()
    min_quote_volume: Decimal = Decimal(0)
    max_spread_pct: Decimal | None = None
    active_only: bool = True
    # Requires ticker bid/ask fields; this does not fetch a depth order book.
    require_bid_ask: bool = False
    # Minimum quote-currency notional on EACH side of the visible order book.
    # A positive value enables fetch_order_book; unsupported venues fail explicitly.
    min_orderbook_depth_quote: Decimal = Decimal(0)
    orderbook_limit: int = 20

    def __post_init__(self) -> None:
        allowed = {"spot", "swap", "future"}
        if (
            not self.market_types
            or not isinstance(self.market_types, tuple)
            or not set(self.market_types).issubset(allowed)
        ):
            raise ValueError("market_types must contain spot, swap and/or future")
        if not isinstance(self.quote_currencies, tuple) or not all(
            isinstance(item, str) and item.strip() for item in self.quote_currencies
        ):
            raise ValueError("quote_currencies must be a tuple of non-empty strings")
        for name, value in (
            ("min_quote_volume", self.min_quote_volume),
            ("min_orderbook_depth_quote", self.min_orderbook_depth_quote),
        ):
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be a finite non-negative Decimal")
        if self.max_spread_pct is not None and (
            not isinstance(self.max_spread_pct, Decimal)
            or not self.max_spread_pct.is_finite()
            or self.max_spread_pct < 0
        ):
            raise ValueError("max_spread_pct must be a finite non-negative Decimal")
        if not isinstance(self.active_only, bool) or not isinstance(self.require_bid_ask, bool):
            raise TypeError("active_only and require_bid_ask must be booleans")
        if (
            isinstance(self.orderbook_limit, bool)
            or not isinstance(self.orderbook_limit, int)
            or not 1 <= self.orderbook_limit <= 1000
        ):
            raise ValueError("orderbook_limit must be an integer between 1 and 1000")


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


def _side_depth(
    levels: Sequence[Any],
    *,
    market: Mapping[str, Any],
) -> Decimal | None:
    """Sum visible depth in quote currency using the market's contract model."""
    is_spot = market.get("spot") is True
    is_linear = market.get("linear") is True
    is_inverse = market.get("inverse") is True
    contract_size = _decimal(market.get("contractSize"))
    if is_spot:
        mode = "spot"
    elif is_linear and not is_inverse and contract_size is not None and contract_size > 0:
        mode = "linear"
    elif is_inverse and not is_linear and contract_size is not None and contract_size > 0:
        mode = "inverse"
    else:
        # Derivative amounts are contracts, not necessarily base-asset units.
        # Unknown contract metadata cannot safely be converted to quote depth.
        return None

    total = Decimal(0)
    for level in levels:
        if not isinstance(level, (list, tuple)) or len(level) < 2:
            return None
        price, amount = _decimal(level[0]), _decimal(level[1])
        if price is None or amount is None or price <= 0 or amount <= 0:
            return None
        if mode == "spot":
            total += price * amount
        elif mode == "linear":
            total += price * amount * contract_size
        else:
            # Inverse contractSize is denominated in quote currency per contract.
            total += amount * contract_size
    return total


class MarketUniverseScanner:
    """Discovers all eligible instruments exposed by one CCXT exchange."""

    def __init__(
        self, exchange: Any, *, exchange_id: str | None = None, concurrency: int = 8
    ) -> None:
        if isinstance(concurrency, bool) or not isinstance(concurrency, int) or concurrency < 1:
            raise ValueError("concurrency must be a positive integer")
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

    async def _fetch_orderbook_depths(
        self, markets: Mapping[str, Mapping[str, Any]], limit: int
    ) -> dict[str, tuple[Decimal | None, Decimal | None]]:
        symbols = tuple(markets)
        fetch_book = getattr(self.exchange, "fetch_order_book", None)
        if not callable(fetch_book):
            raise NotImplementedError(
                "order-book depth filtering requires exchange.fetch_order_book"
            )

        async def one(
            symbol: str,
        ) -> tuple[str, tuple[Decimal | None, Decimal | None]]:
            async with self._semaphore:
                book = await fetch_book(symbol, limit)
            if not isinstance(book, Mapping):
                return symbol, (None, None)
            bids, asks = book.get("bids"), book.get("asks")
            if not isinstance(bids, (list, tuple)) or not isinstance(asks, (list, tuple)):
                return symbol, (None, None)
            market = markets[symbol]
            return symbol, (
                _side_depth(bids, market=market),
                _side_depth(asks, market=market),
            )

        return dict(await asyncio.gather(*(one(symbol) for symbol in symbols)))

    async def scan(
        self, filters: UniverseFilters = UniverseFilters()
    ) -> tuple[MarketCandidate, ...]:
        markets = await self.exchange.load_markets()
        selected: dict[str, Mapping[str, Any]] = {}
        for symbol, market in markets.items():
            if filters.active_only and market.get("active") is not True:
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
            if (
                filters.max_spread_pct is not None
                and (spread is None or spread > filters.max_spread_pct)
            ):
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
                active=market.get("active") if isinstance(market.get("active"), bool) else None,
                bid=bid, ask=ask, last=last,
                quote_volume=quote_volume, spread_pct=spread,
                min_amount=_decimal(amount_limits.get("min")),
                min_cost=_decimal(cost_limits.get("min")),
                amount_precision=_precision(precision.get("amount")),
                price_precision=_precision(precision.get("price")),
                linear=market.get("linear"), inverse=market.get("inverse"),
            ))

        if filters.min_orderbook_depth_quote > 0 and candidates:
            candidate_markets = {
                item.symbol: selected[item.symbol] for item in candidates
            }
            depths = await self._fetch_orderbook_depths(
                candidate_markets, filters.orderbook_limit
            )
            filtered: list[MarketCandidate] = []
            for item in candidates:
                bid_depth, ask_depth = depths[item.symbol]
                if (
                    bid_depth is None or ask_depth is None
                    or bid_depth < filters.min_orderbook_depth_quote
                    or ask_depth < filters.min_orderbook_depth_quote
                ):
                    continue
                filtered.append(replace(
                    item, bid_depth_quote=bid_depth, ask_depth_quote=ask_depth
                ))
            candidates = filtered

        return tuple(sorted(candidates, key=lambda item: (
            -(item.quote_volume or Decimal(0)), item.symbol
        )))

    async def close(self) -> None:
        close = getattr(self.exchange, "close", None)
        if callable(close):
            await close()
