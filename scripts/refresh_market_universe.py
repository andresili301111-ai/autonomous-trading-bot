"""Cloud job: scan public exchange markets and publish a B2 snapshot.

No exchange credentials or order endpoints are used by this job. Venue failures
are recorded explicitly; a snapshot is published only when at least two venues
were scanned successfully.
"""
from __future__ import annotations

import asyncio
import json
import logging
from decimal import Decimal
from typing import Any

import ccxt.async_support as ccxt

from autotrader.market_universe import MarketUniverseScanner, UniverseFilters
from autotrader.market_universe_snapshot import build_snapshot_document
from autotrader.storage.b2 import B2ObjectStore


_LOGGER = logging.getLogger(__name__)

# Each client is configured for one CCXT market family so ticker requests are
# not accidentally routed to Spot only.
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
            results[group_name] = {
                "status": "unavailable",
                "market_count": 0,
                "candidate_count": 0,
                "error_code": "ADAPTER_UNAVAILABLE",
                "candidates": [],
            }
            continue

        exchange = exchange_type({
            "enableRateLimit": True,
            "timeout": 15000,
            "options": {"defaultType": default_type},
        })
        market_count = 0
        try:
            markets = await exchange.load_markets()
            eligible = [
                market for market in markets.values()
                if market.get("active") is True
                and any(bool(market.get(kind)) for kind in market_types)
            ]
            market_count = len(eligible)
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
                raise RuntimeError("no ticker-backed candidates returned")
            results[group_name] = {
                "status": "complete",
                "market_count": market_count,
                "candidate_count": len(candidates),
                "candidates": candidates,
            }
            print(f"{group_name}: {len(candidates)} candidates from {market_count} active markets")
        except Exception as error:  # noqa: BLE001 - record per-venue failures, never use partial venue data.
            results[group_name] = {
                "status": "unavailable",
                "market_count": market_count,
                "candidate_count": 0,
                "error_code": type(error).__name__,
                "candidates": [],
            }
            print(f"{group_name}: unavailable ({type(error).__name__})")
        finally:
            try:
                await exchange.close()
            except Exception as error:  # noqa: BLE001 - cleanup must not mask scan results.
                _LOGGER.warning("exchange client cleanup failed: %s", type(error).__name__)

    successful_venues = {
        group_name.split(":", 1)[0]
        for group_name, result in results.items()
        if result["status"] == "complete"
    }
    if len(successful_venues) < 2:
        raise RuntimeError(
            "fewer than two exchange venues completed successfully; "
            "refusing to replace the last known good B2 snapshot"
        )
    return results


async def main() -> None:
    groups = await collect_groups()
    document = build_snapshot_document(groups)
    body = json.dumps(document, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    store = B2ObjectStore.from_env()
    store.put_bytes(OBJECT_KEY, body, content_type="application/json")
    complete = sum(group["status"] == "complete" for group in groups.values())
    print(
        f"Published {document['total_candidates']} candidates from "
        f"{complete}/{len(groups)} exchange groups to {OBJECT_KEY}"
    )


if __name__ == "__main__":
    asyncio.run(main())
