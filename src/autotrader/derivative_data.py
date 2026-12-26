"""Read-only live OKX EEA futures, perpetual and options discovery.

Uses the official EEA public REST API. It returns provider-sourced instrument
specifications and tickers; no account balances, quotes or executions are
fabricated.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlencode

OKX_PRODUCT_TYPES = {"future": "FUTURES", "option": "OPTION", "perpetual": "SWAP"}


def validate_okx_query(kind: str, family: str, limit: int) -> tuple[str, str, int]:
    kind = kind.lower().strip()
    family = family.upper().strip()
    if kind not in OKX_PRODUCT_TYPES:
        raise ValueError(f"kind must be one of {', '.join(OKX_PRODUCT_TYPES)}")
    if not family or len(family) > 40:
        raise ValueError("family must be a non-empty OKX instrument family")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("limit must be an integer from 1 to 200")
    return kind, family, limit


def _native(value):
    if hasattr(value, "to_py"):
        return value.to_py()
    return value


async def fetch_okx_markets(
    kind: str = "option",
    family: str = "BTC-USD",
    limit: int = 100,
    *,
    fetcher=None,
) -> dict:
    """Read live OKX EEA instrument definitions and tickers; no account auth."""
    kind, family, limit = validate_okx_query(kind, family, limit)
    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    # OKX requires EEA-registered accounts to use the EEA API domain.
    base = "https://eea.okx.com"
    headers = {"Accept": "application/json", "User-Agent": "AutonomousTradingBot/1.0"}
    inst_type = OKX_PRODUCT_TYPES[kind]
    instrument_url = base + "/api/v5/public/instruments?" + urlencode({
        "instType": inst_type, "instFamily": family,
    })
    ticker_url = base + "/api/v5/market/tickers?" + urlencode({"instType": inst_type})

    async def get_json(url: str) -> dict:
        response = await fetcher(url, headers=headers)
        if not response.ok:
            detail = (await response.text())[:200]
            raise RuntimeError(f"OKX EEA public API HTTP {response.status}: {detail}")
        payload = _native(await response.json())
        if not isinstance(payload, dict) or payload.get("code") != "0":
            message = payload.get("msg", "invalid response") if isinstance(payload, dict) else "invalid response"
            raise RuntimeError(f"OKX EEA API error: {message}")
        return payload

    instrument_payload = await get_json(instrument_url)
    ticker_payload = await get_json(ticker_url)
    instruments = instrument_payload.get("data")
    tickers = ticker_payload.get("data")
    if not isinstance(instruments, list) or not isinstance(tickers, list):
        raise RuntimeError("OKX returned an invalid instruments or tickers collection")
    by_id = {
        row.get("instId"): row
        for row in tickers
        if isinstance(row, dict) and row.get("instId")
    }
    markets = []
    for instrument in instruments:
        if not isinstance(instrument, dict) or not instrument.get("instId"):
            continue
        if instrument.get("instFamily") != family:
            continue
        markets.append({
            "instrument": instrument,
            "market": by_id.get(instrument["instId"]),
        })
    markets.sort(key=lambda item: (
        str(item["instrument"].get("expTime") or "9999999999999"),
        str(item["instrument"].get("instId")),
    ))
    return {
        "exchange": "okx",
        "kind": kind,
        "instrument_type": inst_type,
        "family": family,
        "count": len(markets[:limit]),
        "data_timestamp": datetime.now(timezone.utc).isoformat(),
        "source": base,
        "data_mode": "live_public_exchange_api",
        "markets": markets[:limit],
    }
