"""Read-only live OKX EEA futures, perpetual and options discovery.

Uses the official EEA public REST API. It returns provider-sourced instrument
specifications and tickers; no account balances, quotes or executions are
fabricated.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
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

async def fetch_okx_derivatives_catalogue(
    limit: int = 2000,
    *,
    fetcher=None,
) -> dict:
    """Discover every available OKX EEA derivatives family and count live instruments.

    The underlying endpoint is the source of families. Instruments are requested
    one family at a time because the EEA endpoint rejects family lists. Counts are based on
    instrument state, not ticker presence or a hard-coded BTC family.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 2000:
        raise ValueError("limit must be an integer from 1 to 2000")
    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    base = "https://eea.okx.com"
    headers = {"Accept": "application/json", "User-Agent": "AutonomousTradingBot/1.0"}
    products = []
    request_count = 0

    async def get_json(path: str, params: dict) -> dict:
        nonlocal request_count
        # Stay comfortably below OKX's public-data request limits.
        if request_count:
            await asyncio.sleep(0.11)
        request_count += 1
        url = base + path + "?" + urlencode(params)
        response = await fetcher(url, headers=headers)
        if not response.ok:
            detail = (await response.text())[:200]
            raise RuntimeError(
                f"OKX EEA public API HTTP {response.status} for {path} {params}: {detail}"
            )
        payload = _native(await response.json())
        if not isinstance(payload, dict) or payload.get("code") != "0":
            message = payload.get("msg", "invalid response") if isinstance(payload, dict) else "invalid response"
            raise RuntimeError(f"OKX EEA API error: {message}")
        return payload

    for kind, inst_type in OKX_PRODUCT_TYPES.items():
        underlying_payload = await get_json(
            "/api/v5/public/underlying", {"instType": inst_type}
        )
        raw_families = underlying_payload.get("data")
        if not isinstance(raw_families, list):
            raise RuntimeError(f"OKX returned an invalid underlying collection for {inst_type}")

        families = []
        for item in raw_families:
            values = item if isinstance(item, list) else [item]
            for value in values:
                if isinstance(value, str) and value.strip():
                    families.append(value.strip().upper())
        families = sorted(set(families))

        instruments = []
        unavailable_families = []
        if inst_type in ("FUTURES", "SWAP"):
            # OKX permits an unfiltered public instruments catalogue for these types.
            instrument_payload = await get_json(
                "/api/v5/public/instruments", {"instType": inst_type}
            )
            rows = instrument_payload.get("data")
            if not isinstance(rows, list):
                raise RuntimeError(f"OKX returned an invalid instruments collection for {inst_type}")
            instruments.extend(
                row for row in rows
                if isinstance(row, dict) and row.get("instId")
            )
            resolved_families = sorted({
                str(row.get("instFamily") or row.get("uly") or "").upper()
                for row in instruments
                if row.get("instFamily") or row.get("uly")
            })
            resolved_set = set(resolved_families)
            unavailable_families = [
                {
                    "family": family,
                    "reason": "not_available_in_okx_eea_instruments_catalogue",
                }
                for family in families
                if family not in resolved_set
            ]
        else:
            # OPTION requires instFamily; request one family per call.
            resolved_families = []
            for family in families:
                try:
                    instrument_payload = await get_json(
                        "/api/v5/public/instruments",
                        {"instType": inst_type, "instFamily": family},
                    )
                except RuntimeError as error:
                    if "Parameter instFamily error" not in str(error):
                        raise
                    unavailable_families.append({
                        "family": family,
                        "reason": "not_available_in_okx_eea_instruments_catalogue",
                    })
                    continue
                rows = instrument_payload.get("data")
                if not isinstance(rows, list):
                    raise RuntimeError(f"OKX returned an invalid instruments collection for {inst_type}")
                resolved_families.append(family)
                instruments.extend(
                    row for row in rows
                    if isinstance(row, dict) and row.get("instId")
                )

        ticker_by_id = {}
        if families:
            ticker_payload = await get_json(
                "/api/v5/market/tickers", {"instType": inst_type}
            )
            ticker_rows = ticker_payload.get("data")
            if not isinstance(ticker_rows, list):
                raise RuntimeError(f"OKX returned an invalid tickers collection for {inst_type}")
            ticker_by_id = {
                row["instId"]: row
                for row in ticker_rows
                if isinstance(row, dict) and row.get("instId")
            }

        live = [
            row for row in instruments
            if str(row.get("state", "")).lower() == "live"
        ]
        live.sort(key=lambda row: (
            str(row.get("expTime") or "9999999999999"),
            str(row.get("instId")),
        ))
        products.append({
            "kind": kind,
            "instrument_type": inst_type,
            "families_count": len(resolved_families),
            "discovered_families_count": len(families),
            "families": resolved_families,
            "unavailable_families": unavailable_families,
            "total_count": len(instruments),
            "live_count": len(live),
            "non_live_count": len(instruments) - len(live),
            "count": len(live),
            "truncated": len(live) > limit,
            "markets": [
                {"instrument": row, "market": ticker_by_id.get(row["instId"])}
                for row in live[:limit]
            ],
        })

    return {
        "exchange": "okx",
        "region": "EEA",
        "products": products,
        "request_count": request_count,
        "data_timestamp": datetime.now(timezone.utc).isoformat(),
        "source": base,
        "data_mode": "live_public_exchange_api",
    }


async def fetch_okx_market_snapshot(
    inst_id: str,
    kind: str,
    *,
    depth: int = 5,
    fetcher=None,
) -> dict:
    """Fetch a live, exchange-sourced derivatives snapshot from OKX EEA.

    The instrument must exist in the current public instrument catalogue.
    Prices, book levels, mark/index values, funding and Greeks are returned
    only when supplied by OKX. Missing venue fields remain null.
    """
    kind = kind.lower().strip()
    if kind not in OKX_PRODUCT_TYPES:
        raise ValueError(f"kind must be one of {', '.join(OKX_PRODUCT_TYPES)}")
    if not isinstance(inst_id, str) or not inst_id.strip() or len(inst_id) > 80:
        raise ValueError("inst_id must be a non-empty OKX instrument ID")
    if isinstance(depth, bool) or not isinstance(depth, int) or not 1 <= depth <= 50:
        raise ValueError("depth must be an integer from 1 to 50")
    inst_id = inst_id.strip().upper()
    parts = inst_id.split("-")
    if len(parts) < 3:
        raise ValueError("instrument ID does not look like an OKX derivative")
    family = "-".join(parts[:2])
    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    base = "https://eea.okx.com"
    headers = {"Accept": "application/json", "User-Agent": "AutonomousTradingBot/1.0"}

    async def get_json(path: str, params: dict) -> dict:
        url = base + path + "?" + urlencode(params)
        response = await fetcher(url, headers=headers)
        if not response.ok:
            detail = (await response.text())[:200]
            raise RuntimeError(f"OKX EEA public API HTTP {response.status}: {detail}")
        payload = _native(await response.json())
        if not isinstance(payload, dict) or payload.get("code") != "0":
            message = payload.get("msg", "invalid response") if isinstance(payload, dict) else "invalid response"
            raise RuntimeError(f"OKX EEA API error: {message}")
        return payload

    inst_type = OKX_PRODUCT_TYPES[kind]
    catalogue = await get_json(
        "/api/v5/public/instruments",
        {"instType": inst_type, "instFamily": family},
    )
    instrument = next(
        (
            item for item in catalogue.get("data", [])
            if isinstance(item, dict) and item.get("instId") == inst_id
        ),
        None,
    )
    if instrument is None:
        raise ValueError(f"{inst_id} is not an active {kind} instrument in OKX EEA")

    ticker_payload = await get_json("/api/v5/market/ticker", {"instId": inst_id})
    ticker_rows = ticker_payload.get("data")
    if not isinstance(ticker_rows, list) or not ticker_rows:
        raise RuntimeError("OKX returned an empty ticker collection")
    ticker = ticker_rows[0]
    if not isinstance(ticker, dict) or ticker.get("instId") != inst_id:
        raise RuntimeError("OKX ticker instrument does not match the requested instrument")
    if not ticker.get("last"):
        raise RuntimeError("OKX ticker has no last traded price")

    book_payload = await get_json(
        "/api/v5/market/books", {"instId": inst_id, "sz": str(depth)}
    )
    book_rows = book_payload.get("data")
    if not isinstance(book_rows, list) or not book_rows:
        raise RuntimeError("OKX returned an empty order-book collection")
    book = book_rows[0]
    # OKX /market/books intentionally omits instId from each returned book row.
    # The request is already scoped by instId; validate the documented book schema.
    if not isinstance(book, dict):
        raise RuntimeError("OKX returned an invalid order-book row")
    if not isinstance(book.get("bids"), list) or not isinstance(book.get("asks"), list):
        raise RuntimeError("OKX order book is missing bids or asks arrays")

    mark_payload = await get_json(
        "/api/v5/public/mark-price",
        {"instType": inst_type, "instId": inst_id},
    )
    mark_rows = mark_payload.get("data", [])
    mark = next(
        (row for row in mark_rows if isinstance(row, dict) and row.get("instId") == inst_id),
        None,
    )

    underlying = instrument.get("uly") or instrument.get("instFamily") or family
    index_payload = await get_json(
        "/api/v5/market/index-tickers", {"instId": underlying}
    )
    index_rows = index_payload.get("data", [])
    index_ticker = (
        next((row for row in index_rows if isinstance(row, dict)), None)
        if isinstance(index_rows, list) else None
    )

    funding = None
    open_interest = None
    if kind == "perpetual":
        funding_payload = await get_json(
            "/api/v5/public/funding-rate", {"instId": inst_id}
        )
        oi_payload = await get_json(
            "/api/v5/public/open-interest",
            {"instType": "SWAP", "instId": inst_id},
        )
        funding_rows = funding_payload.get("data", [])
        oi_rows = oi_payload.get("data", [])
        funding = (
            next((row for row in funding_rows if isinstance(row, dict)), None)
            if isinstance(funding_rows, list) else None
        )
        open_interest = (
            next((row for row in oi_rows if isinstance(row, dict)), None)
            if isinstance(oi_rows, list) else None
        )

    option_greeks = None
    if kind == "option":
        summary_payload = await get_json(
            "/api/v5/public/opt-summary", {"instFamily": family}
        )
        option_rows = summary_payload.get("data", [])
        option_greeks = (
            next(
                (
                    row for row in option_rows
                    if isinstance(row, dict) and row.get("instId") == inst_id
                ),
                None,
            )
            if isinstance(option_rows, list) else None
        )

    bid = ticker.get("bidPx")
    ask = ticker.get("askPx")
    spread = None
    if bid not in (None, "", "0") and ask not in (None, "", "0"):
        bid_value, ask_value = Decimal(str(bid)), Decimal(str(ask))
        if bid_value > 0 and ask_value >= bid_value:
            spread = str(ask_value - bid_value)

    return {
        "exchange": "okx",
        "kind": kind,
        "instrument_id": inst_id,
        "instrument": instrument,
        "ticker": ticker,
        "order_book": book,
        "mark_price": mark,
        "index_ticker": index_ticker,
        "funding": funding,
        "open_interest": open_interest,
        "option_greeks": option_greeks,
        "bid_ask_spread": spread,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "exchange_timestamps": {
            "ticker": ticker.get("ts"),
            "order_book": book.get("ts"),
            "mark_price": mark.get("ts") if mark else None,
            "index": index_ticker.get("ts") if index_ticker else None,
            "funding": funding.get("fundingTime") if funding else None,
            "open_interest": open_interest.get("ts") if open_interest else None,
            "option_greeks": option_greeks.get("ts") if option_greeks else None,
        },
        "source": base,
        "data_mode": "live_public_exchange_api",
    }

async def fetch_okx_option_surface(
    underlying: str = "BTC-USD",
    limit: int = 200,
    *,
    fetcher=None,
) -> dict:
    """Return the live OKX option chain joined to exchange-fitted IV and Greeks.

    This is an observed market surface, not a model-generated or interpolated
    surface. Missing exchange quotes are omitted rather than filled in.
    """
    _, underlying, limit = validate_okx_query("option", underlying, limit)
    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    catalogue = await fetch_okx_markets(
        "option", underlying, limit=limit, fetcher=fetcher
    )
    url = "https://eea.okx.com/api/v5/public/opt-summary?" + urlencode({
        "instFamily": underlying,
    })
    response = await fetcher(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "AutonomousTradingBot/1.0",
        },
    )
    if not response.ok:
        detail = (await response.text())[:200]
        raise RuntimeError(f"OKX EEA option summary HTTP {response.status}: {detail}")
    payload = _native(await response.json())
    if not isinstance(payload, dict) or payload.get("code") != "0":
        message = payload.get("msg", "invalid response") if isinstance(payload, dict) else "invalid response"
        raise RuntimeError(f"OKX EEA option summary error: {message}")
    summary_rows = payload.get("data")
    if not isinstance(summary_rows, list) or not summary_rows:
        raise RuntimeError(
            f"OKX returned no fitted option market data for {underlying}; no IV surface was fabricated"
        )
    summaries = {
        row.get("instId"): row
        for row in summary_rows
        if isinstance(row, dict) and row.get("instId")
    }
    points = []
    for market in catalogue["markets"]:
        instrument = market["instrument"]
        inst_id = instrument["instId"]
        summary = summaries.get(inst_id)
        if summary is None:
            continue
        points.append({
            "instrument_id": inst_id,
            "underlying": summary.get("uly") or underlying,
            "expiry": instrument.get("expTime"),
            "strike": instrument.get("stk"),
            "option_type": instrument.get("optType"),
            "instrument_state": instrument.get("state"),
            "market": market.get("market"),
            "implied_volatility": summary.get("markVol"),
            "bid_implied_volatility": summary.get("bidVol"),
            "ask_implied_volatility": summary.get("askVol"),
            "realized_volatility": summary.get("realVol"),
            "forward_price": summary.get("fwdPx"),
            "underlying_index_price": summary.get("idxPx"),
            "delta": summary.get("delta"),
            "gamma": summary.get("gamma"),
            "vega": summary.get("vega"),
            "theta": summary.get("theta"),
            "black_scholes_delta": summary.get("deltaBS"),
            "black_scholes_gamma": summary.get("gammaBS"),
            "black_scholes_vega": summary.get("vegaBS"),
            "black_scholes_theta": summary.get("thetaBS"),
            "exchange_timestamp": summary.get("ts"),
        })

    if not points:
        raise RuntimeError(
            f"OKX returned no option IV/Greek observations for listed {underlying} instruments"
        )
    points.sort(key=lambda point: (
        str(point.get("expiry") or ""),
        Decimal(str(point.get("strike") or "0")),
        str(point.get("option_type") or ""),
    ))
    return {
        "exchange": "okx",
        "underlying": underlying,
        "count": len(points),
        "points": points,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source": "https://eea.okx.com/api/v5/public/opt-summary",
        "data_mode": "live_exchange_option_surface",
        "surface_method": "exchange_fitted_mark_implied_volatility",
        "interpolation": False,
        "extrapolation": False,
    }

