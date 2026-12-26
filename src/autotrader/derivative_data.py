"""Read-only live Deribit futures/options discovery using its public JSON-RPC HTTP API.

No credentials are required for these public endpoints. The adapter returns
provider-sourced instrument metadata and book summaries; it does not invent
quotes, Greeks, funding rates, or execution results.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlencode

SUPPORTED_CURRENCIES = ("BTC", "ETH", "USDC")
SUPPORTED_KINDS = ("future", "option")


def validate_derivative_query(currency: str, kind: str, limit: int) -> tuple[str, str, int]:
    currency = currency.upper().strip()
    kind = kind.lower().strip()
    if currency not in SUPPORTED_CURRENCIES:
        raise ValueError(f"currency must be one of {', '.join(SUPPORTED_CURRENCIES)}")
    if kind not in SUPPORTED_KINDS:
        raise ValueError(f"kind must be one of {', '.join(SUPPORTED_KINDS)}")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("limit must be an integer from 1 to 200")
    return currency, kind, limit


def _native(value):
    if hasattr(value, "to_py"):
        return value.to_py()
    return value


async def fetch_deribit_markets(
    currency: str = "BTC",
    kind: str = "option",
    limit: int = 100,
    *,
    fetcher=None,
) -> dict:
    currency, kind, limit = validate_derivative_query(currency, kind, limit)
    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    base = "https://www.deribit.com/api/v2"
    headers = {"Accept": "application/json", "User-Agent": "AutonomousTradingBot/1.0"}
    instruments_url = base + "/public/get_instruments?" + urlencode({
        "currency": currency, "kind": kind, "expired": "false",
    })
    summary_url = base + "/public/get_book_summary_by_currency?" + urlencode({
        "currency": currency, "kind": kind,
    })

    async def get_json(url: str) -> dict:
        response = await fetcher(url, headers=headers)
        if not response.ok:
            detail = (await response.text())[:200]
            raise RuntimeError(f"Deribit public API HTTP {response.status}: {detail}")
        payload = _native(await response.json())
        if payload.get("error"):
            raise RuntimeError(f"Deribit API error: {payload['error']}")
        if "result" not in payload:
            raise RuntimeError("Deribit response missing result")
        return payload

    instrument_payload = await get_json(instruments_url)
    summary_payload = await get_json(summary_url)
    instruments = instrument_payload["result"]
    summaries = summary_payload["result"]
    if not isinstance(instruments, list) or not isinstance(summaries, list):
        raise RuntimeError("Deribit returned an invalid instrument or summary collection")

    by_name = {
        row.get("instrument_name"): row
        for row in summaries
        if isinstance(row, dict) and row.get("instrument_name")
    }
    markets = []
    for instrument in instruments:
        if not isinstance(instrument, dict) or not instrument.get("instrument_name"):
            continue
        name = instrument["instrument_name"]
        summary = by_name.get(name, {})
        markets.append({
            "instrument": instrument,
            "market": summary or None,
        })
    markets.sort(
        key=lambda item: (
            int(item["instrument"].get("expiration_timestamp") or 0),
            str(item["instrument"].get("instrument_name")),
        )
    )
    return {
        "exchange": "deribit",
        "currency": currency,
        "kind": kind,
        "count": len(markets[:limit]),
        "data_timestamp": datetime.now(timezone.utc).isoformat(),
        "source": base,
        "data_mode": "live_public_exchange_api",
        "markets": markets[:limit],
    }
