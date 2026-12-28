"""Cloud job: scan public exchange markets and publish one complete B2 snapshot.

No exchange credentials or order endpoints are used by this job.
"""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from typing import Any

import ccxt.async_support as ccxt

from autotrader.market_universe import MarketUniverseScanner, UniverseFilters
from autotrader.market_universe_snapshot import build_snapshot_document
from autotrader.storage.b2 import B2ObjectStore


# Keep the exchange matrix explicit: each client is configured for one CCXT
# market family so ticker requests are not accidentally routed to Spot only.
EXCHANGE_GROUPS = (
    ("bybit:spot", "bybit", "spot", ("spot",)),
    ("bybit:derivatives", "bybit", "swap", ("swap", "future")),
    ("binance:spot", "binance", "spot", ("spot",)),
    ("binance:derivatives", "binanceusdm", "future", ("swap", "future")),
    ("okx:spot", "okx", "spot", ("spot",)),
    ("okx:derivatives", "okx", "swap", ("swap", "future")),
    ("kraken:spot", "kraken", "spot", ("spot",)),
    ("krakenfutures:derivatives", "krakenfutures", "future", ("swap", "future")),
)
OBJECT_KEY = "market-universe/latest.json"


async def collect_groups() -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for group_name, exchange_class, default_type, market_types in EXCHANGE_GROUPS:
        exchange_type = getattr(ccxt, exchange_class, None)
        if exchange_type is None:
            raise RuntimeError(f"CCXT exchange adapter is unavailable: {exchange_class}")
        exchange = exchange_type({
            "enableRateLimit": True,
            "timeout": 15000,
            "options": {"defaultType": default_type},
        })
        try:
            markets = await exchange.load_markets()
            eligible = [
                market for market in markets.values()
                if market.get("active") is True
                and any(bool(market.get(kind)) for kind in market_types)
            ]
            if not eligible:
                results[group_name] = {
                    "status": "no_active_markets",
                    "market_count": 0,
                    "candidate_count": 0,
                    "candidates": [],
                }
                continue

            scanner = MarketUniverseScanner(exchange, exchange_id=group_name)
            candidates = await scanner.scan(UniverseFilters(
                market_types=market_types,
                active_only=True,
                min_quote_volume=Decimal(0),
                require_bid_ask=False,
            ))
            if not candidates:
                raise RuntimeError(
                    f"{group_name} exposed {len(eligible)} active markets but returned "
                    "no ticker-backed candidates; refusing to publish a partial snapshot"
                )
            results[group_name] = {
                "status": "complete",
                "market_count": len(eligible),
                "candidate_count": len(candidates),
                "candidates": candidates,
            }
            print(f"{group_name}: {len(candidates)} candidates from {len(eligible)} active markets")
        finally:
            await exchange.close()
    return results


async def main() -> None:
    groups = await collect_groups()
    document = build_snapshot_document(groups)
    body = json.dumps(document, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    store = B2ObjectStore.from_env()
    store.put_bytes(OBJECT_KEY, body, content_type="application/json")
    print(
        f"Published {document['total_candidates']} market candidates "
        f"across {len(groups)} exchange groups to {OBJECT_KEY}"
    )


if __name__ == "__main__":
    asyncio.run(main())
