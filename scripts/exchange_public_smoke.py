"""Live, public-only REST and WebSocket smoke checks for supported venue products.

No API keys are read. The script only loads public markets, fetches one ticker,
and waits for one public WebSocket ticker update per venue/product.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import ccxt.pro as ccxt


TARGETS = (
    ("binance", "spot"),
    ("binance", "future"),
    ("bybit", "spot"),
    ("bybit", "swap"),
    ("okx", "spot"),
    ("okx", "swap"),
)


def choose_symbol(markets: dict[str, Any], market_type: str) -> str:
    candidates = [
        market for market in markets.values()
        if market.get(market_type) and market.get("active") is not False
        and market.get("quote") == "USDT"
    ]
    if not candidates:
        raise RuntimeError(f"No active USDT-quoted {market_type} markets returned")
    preferred = next((m for m in candidates if m.get("base") == "BTC"), None)
    selected = preferred or min(candidates, key=lambda item: item["symbol"])
    return selected["symbol"]


async def check(exchange_id: str, market_type: str) -> dict[str, Any]:
    factory = getattr(ccxt, exchange_id)
    exchange = factory({
        "enableRateLimit": True,
        "options": {"defaultType": market_type},
    })
    try:
        markets = await exchange.load_markets()
        symbol = choose_symbol(markets, market_type)
        market = markets[symbol]
        ticker = await exchange.fetch_ticker(symbol)
        order_book = await exchange.fetch_order_book(symbol, limit=5)
        ws_ticker = await asyncio.wait_for(exchange.watch_ticker(symbol), timeout=20)
        if ticker.get("last") is None or ws_ticker.get("last") is None:
            raise RuntimeError("REST or WebSocket ticker did not include last price")
        if not order_book.get("bids") or not order_book.get("asks"):
            raise RuntimeError("REST order book did not include both sides")
        limits = market.get("limits") or {}
        precision = market.get("precision") or {}
        return {
            "exchange": exchange_id,
            "market_type": market_type,
            "status": "ok",
            "market_count": sum(
                1 for item in markets.values()
                if item.get(market_type) and item.get("active") is not False
            ),
            "sample_symbol": symbol,
            "rest_last": str(ticker["last"]),
            "websocket_last": str(ws_ticker["last"]),
            "best_bid": str(order_book["bids"][0][0]),
            "best_ask": str(order_book["asks"][0][0]),
            "precision": precision,
            "limits": limits,
        }
    finally:
        await exchange.close()


def is_region_block(error: BaseException) -> bool:
    message = str(error).lower()
    return (
        "451" in message
        or "restricted location" in message
        or "cloudfront distribution is configured to block access from your country" in message
    )


async def main() -> None:
    results = await asyncio.gather(
        *(check(exchange_id, market_type) for exchange_id, market_type in TARGETS),
        return_exceptions=True,
    )
    failed = False
    for target, result in zip(TARGETS, results, strict=True):
        if isinstance(result, BaseException):
            region_blocked = is_region_block(result)
            failed = failed or not region_blocked
            print(json.dumps({
                "exchange": target[0],
                "market_type": target[1],
                "status": "blocked_by_region" if region_blocked else "failed",
                "error": f"{type(result).__name__}: {result}",
                "note": (
                    "Not verified from this runner; do not bypass regional restrictions."
                    if region_blocked else None
                ),
            }, sort_keys=True))
        else:
            print(json.dumps(result, sort_keys=True, default=str))
    if failed:
        raise SystemExit("One or more public exchange smoke checks failed")


if __name__ == "__main__":
    asyncio.run(main())
