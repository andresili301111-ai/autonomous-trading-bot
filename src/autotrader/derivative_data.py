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
OKX_PRODUCT_TYPES = {"future": "FUTURES", "option": "OPTION", "perpetual": "SWAP"}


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

async def fetch_okx_markets(
    kind: str = "option",
    family: str = "BTC-USD",
    limit: int = 100,
    *,
    fetcher=None,
) -> dict:
    """Read live OKX EEA instrument definitions and tickers; no account auth."""
    kind = kind.lower().strip()
    family = family.upper().strip()
    if kind not in OKX_PRODUCT_TYPES:
        raise ValueError(f"kind must be one of {', '.join(OKX_PRODUCT_TYPES)}")
    if not family or len(family) > 40:
        raise ValueError("family must be a non-empty OKX instrument family")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("limit must be an integer from 1 to 200")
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
            raise RuntimeError(f"OKX EEA API error: {payload.get('msg', 'invalid response')}")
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
