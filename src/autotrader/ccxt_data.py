"""Read-only public market-data adapter for CCXT-supported exchanges.

No API credentials are accepted and this module never submits orders.
"""
from __future__ import annotations

from contextlib import suppress
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from autotrader.contracts import Bar


class CCXTMarketDataProvider:
    """Fetch public OHLCV data and market metadata through CCXT."""

    def __init__(self, exchange_id: str, *, market_type: str = "spot",
                 sandbox: bool = False, exchange: Any | None = None) -> None:
        if market_type not in {"spot", "swap", "future"}:
            raise ValueError("market_type must be spot, swap, or future")
        if exchange is None:
            try:
                import ccxt
            except ImportError as error:
                raise RuntimeError(
                    'CCXT is optional; install with pip install -e ".[exchange-data]"'
                ) from error
            exchange_class = getattr(ccxt, exchange_id, None)
            if exchange_class is None:
                raise ValueError(f"unknown CCXT exchange: {exchange_id}")
            exchange = exchange_class({
                "enableRateLimit": True,
                "options": {"defaultType": market_type},
            })
        self.exchange = exchange
        self.exchange_id = exchange_id
        self.market_type = market_type
        if sandbox:
            setter = getattr(self.exchange, "set_sandbox_mode", None)
            if not callable(setter):
                self._close_exchange()
                raise ValueError(f"{exchange_id} does not expose sandbox mode through CCXT")
            try:
                setter(True)
            except Exception:
                self._close_exchange()
                raise

    def list_markets(self, *, active_only: bool = True) -> tuple[dict[str, Any], ...]:
        """Return normalized market metadata for the selected market type."""
        markets = self.exchange.load_markets()
        result = []
        for symbol, market in markets.items():
            if active_only and market.get("active") is False:
                continue
            if not market.get(self.market_type, False):
                continue
            result.append({
                "symbol": symbol, "base": market.get("base"),
                "quote": market.get("quote"), "active": market.get("active"),
                "type": self.market_type, "linear": market.get("linear"),
                "inverse": market.get("inverse"),
                "contract": market.get("contract", False),
                "settle": market.get("settle"), "limits": market.get("limits", {}),
                "precision": market.get("precision", {}),
            })
        return tuple(sorted(result, key=lambda item: item["symbol"]))

    def get_bars(self, symbol: str, start: datetime, end: datetime, interval: str,
                 *, limit: int = 500) -> tuple[Bar, ...]:
        """Fetch public OHLCV bars in the half-open [start, end) range."""
        for label, value in (("start", start), ("end", end)):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{label} must be timezone-aware")
        if start >= end:
            raise ValueError("start must be earlier than end")
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        cursor_ms = int(start.timestamp() * 1000)
        end_ms = int(end.timestamp() * 1000)
        rows_by_timestamp: dict[int, list[Any]] = {}
        last_page_max: int | None = None

        # CCXT's limit is per request, not the total requested range. Walk
        # forward until the range is exhausted or the venue has no more data.
        while cursor_ms < end_ms:
            page = self.exchange.fetch_ohlcv(
                symbol, timeframe=interval, since=cursor_ms, limit=limit
            )
            if not page:
                break
            page_timestamps: list[int] = []
            for row in page:
                if len(row) < 6:
                    raise ValueError("exchange returned an OHLCV row with fewer than 6 fields")
                timestamp_ms = int(row[0])
                page_timestamps.append(timestamp_ms)
                if cursor_ms <= timestamp_ms < end_ms:
                    rows_by_timestamp[timestamp_ms] = row

            page_max = max(page_timestamps)
            if last_page_max is not None and page_max <= last_page_max:
                if len(page) >= limit:
                    raise RuntimeError(
                        "exchange OHLCV pagination made no forward progress; refusing partial history"
                    )
                break
            last_page_max = page_max
            if page_max >= end_ms:
                break
            # Some venues silently cap page size below the requested limit.
            # Continue until an empty/no-progress page rather than treating a
            # short page as proof that the requested time range is complete.
            cursor_ms = page_max + 1

        bars: list[Bar] = []
        for timestamp_ms, row in sorted(rows_by_timestamp.items()):
            timestamp = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
            values = [Decimal(str(value)) for value in row[1:6]]
            bars.append(Bar(symbol=symbol, timestamp=timestamp, open=values[0],
                            high=values[1], low=values[2], close=values[3],
                            volume=values[4]))
        if not bars:
            raise ValueError(f"no OHLCV bars returned for {symbol!r} in the requested range")
        return tuple(bars)

    def fetch_funding_rate(self, symbol: str) -> dict[str, Any]:
        """Fetch current public funding rate where the exchange supports it."""
        method = getattr(self.exchange, "fetch_funding_rate", None)
        if method is None:
            raise NotImplementedError(
                f"{self.exchange_id} does not support funding-rate queries"
            )
        return method(symbol)

    def _close_exchange(self) -> None:
        close = getattr(self.exchange, "close", None)
        if callable(close):
            with suppress(Exception):
                close()

    def close(self) -> None:
        """Release the CCXT client if it exposes a close method."""
        close = getattr(self.exchange, "close", None)
        if callable(close):
            close()
