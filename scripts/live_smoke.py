"""Read-only live smoke checks against the deployed Worker and real exchange APIs."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://autonomous-trading-bot.fernjs44.workers.dev"
MARKETS = (
    ("okx", "BTC-USDT"),
    ("kraken", "XBTUSD"),
    ("coinbase", "BTC-USD"),
    ("mexc", "BTCUSDT"),
    ("kucoin", "BTC-USDT"),
    ("bitstamp", "BTCUSD"),
    ("gemini", "BTCUSD"),
    ("cryptocom", "BTC-USDT"),
    ("gateio", "BTC_USDT"),
    ("bitfinex", "BTCUSD"),
)


def get(url: str):
    request = Request(url, headers={"User-Agent": "autonomous-trading-bot-live-smoke/1.0"})
    with urlopen(request, timeout=25) as response:
        return response.status, response.headers.get("content-type", ""), response.read()


def json_get(url: str):
    try:
        status, content_type, body = get(url)
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code}: {detail}") from error
    if "json" not in content_type:
        raise RuntimeError(f"expected JSON from {url}, got {content_type}: {body[:500]!r}")
    return status, json.loads(body)


def json_post(url: str, payload: dict):
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"User-Agent": "autonomous-trading-bot-live-smoke/1.0", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=25) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code}: {detail}") from error


def main() -> int:
    failures = []
    expected_providers = {name for name, _ in MARKETS}
    deployment_ready = False
    for attempt in range(30):
        try:
            _, current = json_get(BASE + "/market-data/providers")
            _, capabilities = json_get(BASE + "/engine/capabilities")
            research = set(capabilities.get("research", []))
            derivative_feeds = set(capabilities.get("derivative_market_data", []))
            if (
                set(current.get("providers", [])) == expected_providers
                and "black_scholes_merton" in research
                and "american_option_crr" in research
                and "bsm_implied_volatility" in research
                and "multi_asset_pretrade_risk" in research
                and {"okx_options", "okx_futures"}.issubset(derivative_feeds)
                and "okx_authenticated_read_only_account_snapshot"
                    in set(capabilities.get("account_access", []))
            ):
                deployment_ready = True
                break
        except (HTTPError, URLError, TimeoutError, RuntimeError, ValueError):
            pass
        time.sleep(10)
    if not deployment_ready:
        raise RuntimeError("deployed Worker did not expose the expected ten-provider and OKX-derivatives build within five minutes")

    status, health = json_get(BASE + "/health")
    assert status == 200 and health.get("ok") is True
    assert health.get("live_execution") == "not_implemented"

    providers = current
    assert set(providers.get("providers", [])) == expected_providers, (
        f"deployed provider list changed during smoke test: {providers.get('providers', [])}"
    )

    status, content_type, html = get(BASE + "/app")
    assert status == 200 and "text/html" in content_type
    assert b"Market monitor" in html and b"Telegram" in html
    assert b"Paper sessions" not in html and b"Live orders" in html

    for exchange, symbol in MARKETS:
        query = urlencode({
            "exchange": exchange,
            "symbol": symbol,
            "interval": "1m",
            "limit": 2,
        })
        try:
            last_error = None
            for attempt in range(3):
                try:
                    status, payload = json_get(BASE + "/market-data/klines?" + query)
                    if status != 200 or payload.get("ok") is not True:
                        raise RuntimeError(f"HTTP {status}: {payload}")
                    last_error = None
                    break
                except (HTTPError, URLError, TimeoutError, RuntimeError) as error:
                    last_error = error
                    if exchange != "gateio" or attempt == 2:
                        raise
                    time.sleep(2)
            if last_error is not None:
                raise last_error
            candles = payload.get("candles", [])
            if not candles:
                raise RuntimeError("exchange returned no completed candles")
            timestamps = [item["timestamp"] for item in candles]
            if timestamps != sorted(timestamps):
                raise RuntimeError("candles are not chronological")
            latest_time = datetime.fromisoformat(timestamps[-1].replace("Z", "+00:00"))
            if latest_time.tzinfo is None or latest_time.utcoffset() is None:
                raise RuntimeError("candle timestamp is not timezone-aware")
            age = datetime.now(timezone.utc) - latest_time.astimezone(timezone.utc)
            if age < timedelta(seconds=-60) or age > timedelta(minutes=10):
                raise RuntimeError(f"latest completed candle is stale or future-dated: age={age}")
            if any(float(item["close"]) <= 0 for item in candles):
                raise RuntimeError("exchange returned a non-positive close")
            if payload.get("data_mode") != "live_public_exchange_api":
                raise RuntimeError("response is not marked as live public exchange data")
            print(f"PASS {exchange}: {len(candles)} real completed candles; latest={timestamps[-1]}")
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, AssertionError, RuntimeError) as error:
            failures.append((exchange, str(error)))
            print(f"FAIL {exchange}: {error}")

    math_checks = (
        ("/quant/option/black76", {
            "forward": 100, "strike": 100, "time_to_expiry_years": 1,
            "volatility": 0.2, "risk_free_rate": 0, "right": "call",
        }, lambda result: abs(result["result"]["price"] - 7.9655674554) < 1e-7),
        ("/quant/option/black-scholes", {
            "spot": 100, "strike": 100, "time_to_expiry_years": 1,
            "volatility": 0.2, "risk_free_rate": 0.05, "dividend_yield": 0,
            "right": "call",
        }, lambda result: abs(result["result"]["price"] - 10.4505835722) < 1e-7),
        ("/quant/option/american-binomial", {
            "spot": 100, "strike": 100, "time_to_expiry_years": 1,
            "volatility": 0.2, "risk_free_rate": 0.05, "dividend_yield": 0,
            "right": "call", "steps": 400,
        }, lambda result: abs(result["result"]["price"] - 10.4505835722) < 0.03),
        ("/quant/option/implied-volatility-bsm", {
            "market_price": 10.4505835722, "spot": 100, "strike": 100,
            "time_to_expiry_years": 1, "risk_free_rate": 0.05,
            "dividend_yield": 0, "right": "call",
        }, lambda result: abs(result["implied_volatility"] - 0.2) < 1e-7),
        ("/quant/futures/pnl", {
            "multiplier": 1, "quantity": 2, "side": "long",
            "entry_price": 100, "exit_price": 110, "mark_price": 110,
            "funding_rate": 0.001,
        }, lambda result: abs(result["realized_price_pnl"] - 20) < 1e-10),
    )
    for path, body, validator in math_checks:
        try:
            status, result = json_post(BASE + path, body)
            if status != 200 or result.get("ok") is not True or not validator(result):
                raise RuntimeError(f"quant endpoint returned invalid calculation: {result}")
            print(f"PASS {path}: calculation matches independent reference")
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, RuntimeError) as error:
            failures.append((path, str(error)))
            print(f"FAIL {path}: {error}")

    risk_payload = {
        "policy": {
            "max_order_notional": "5000", "max_gross_exposure": "20000",
            "max_leverage": "3", "max_margin_utilization": "0.65",
            "max_daily_loss_fraction": "0.05", "max_drawdown_fraction": "0.15",
            "max_abs_delta_notional": "10000", "max_abs_option_vega": "500",
            "max_abs_option_gamma": "100", "max_open_positions": 8,
            "allow_margin": True, "allow_futures": True,
            "allow_perpetuals": True, "allow_options": True,
        },
        "state": {
            "equity": "10000", "free_collateral": "7000",
            "initial_margin": "1000", "maintenance_margin": "300",
            "gross_exposure": "5000", "net_delta_notional": "1000",
            "option_vega": "20", "option_gamma": "2",
            "daily_loss_fraction": "0.01", "drawdown_fraction": "0.02",
            "open_positions_count": 2,
        },
        "proposal": {
            "product": "future", "side": "buy", "quantity": "1",
            "order_notional": "1000", "initial_margin_change": "200",
            "gross_exposure_change": "1000", "delta_notional_change": "1000",
            "option_vega_change": "0", "option_gamma_change": "0",
            "current_instrument_quantity": "0", "reduce_only": False,
            "opens_new_position": True,
        },
    }
    try:
        status, result = json_post(BASE + "/risk/pretrade", risk_payload)
        if status != 200 or result.get("ok") is not True or result.get("allowed") is not True:
            raise RuntimeError(f"pre-trade risk approval returned invalid result: {result}")
        print("PASS /risk/pretrade: multi-asset policy and account state evaluated")
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, RuntimeError) as error:
        failures.append(("risk-pretrade", str(error)))
        print(f"FAIL risk-pretrade: {error}")

    try:
        catalogue_status, catalogue = json_get(BASE + "/derivatives/catalogue?limit=2000")
        if catalogue_status != 200 or catalogue.get("ok") is not True:
            raise RuntimeError(f"OKX EEA full catalogue failed: {catalogue}")
        if catalogue.get("data_mode") != "live_public_exchange_api":
            raise RuntimeError("full catalogue is not marked as live exchange data")
        products = {item["kind"]: item for item in catalogue.get("products", [])}
        if set(products) != {"future", "perpetual", "option"}:
            raise RuntimeError(f"catalogue product types are incomplete: {sorted(products)}")
        for kind, product in products.items():
            if product["live_count"] != len(product.get("markets", [])) and not product.get("truncated"):
                raise RuntimeError(f"{kind} live count does not match returned live instruments")
            if product["total_count"] < product["live_count"]:
                raise RuntimeError(f"{kind} total count is below live count")
            if any(row.get("instrument", {}).get("state") != "live" for row in product.get("markets", [])):
                raise RuntimeError(f"{kind} catalogue contains non-live instruments")
            if not product.get("families") and product["total_count"]:
                raise RuntimeError(f"{kind} has instruments but no discovered families")
            print(
                f"PASS okx-{kind}-catalogue: {product['live_count']} live / "
                f"{product['total_count']} total across {product['families_count']} families"
            )
            active_markets = product.get("markets", [])
            if not active_markets:
                print(f"INFO okx-{kind}: no live instruments currently listed by OKX EEA")
                continue
            instrument_id = active_markets[0]["instrument"]["instId"]
            snapshot_query = urlencode({
                "exchange": "okx", "kind": kind, "instId": instrument_id, "depth": 5,
            })
            snapshot_status, snapshot = json_get(
                BASE + "/derivatives/snapshot?" + snapshot_query
            )
            if snapshot_status != 200 or snapshot.get("ok") is not True:
                raise RuntimeError(f"OKX {kind} live market snapshot failed: {snapshot}")
            if snapshot.get("data_mode") != "live_public_exchange_api":
                raise RuntimeError("derivatives snapshot is not marked as live exchange data")
            if snapshot.get("instrument_id") != instrument_id:
                raise RuntimeError("derivatives snapshot instrument ID does not match request")
            ticker = snapshot.get("ticker") or {}
            book = snapshot.get("order_book") or {}
            if not ticker.get("last") or not book.get("bids") or not book.get("asks"):
                raise RuntimeError("live ticker or two-sided order book is missing")
            if kind == "perpetual" and (
                snapshot.get("funding") is None or snapshot.get("open_interest") is None
            ):
                raise RuntimeError("perpetual funding rate or open interest is missing")
            if kind == "option" and snapshot.get("option_greeks") is not None:
                greeks = snapshot["option_greeks"]
                if not all(key in greeks for key in ("delta", "gamma", "vega", "theta")):
                    raise RuntimeError("OKX option Greeks payload is incomplete")
            print(f"PASS okx-{kind}-snapshot: live ticker and order book for {instrument_id}")
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, RuntimeError) as error:
        failures.append(("okx-full-catalogue", str(error)))
        print(f"FAIL okx-full-catalogue: {error}")

    try:
        surface_query = urlencode({"uly": "BTC-USD", "limit": 100})
        surface_status, surface = json_get(
            BASE + "/derivatives/options/surface?" + surface_query
        )
        points = surface.get("points", [])
        quoted = [
            point for point in points
            if point.get("implied_volatility") not in (None, "")
        ]
        if (
            surface_status != 200
            or surface.get("ok") is not True
            or surface.get("data_mode") != "live_exchange_option_surface"
            or not quoted
        ):
            raise RuntimeError(f"OKX live option IV surface returned no real quotes: {surface}")
        if surface.get("interpolation") is not False or surface.get("extrapolation") is not False:
            raise RuntimeError("option surface must not interpolate or extrapolate missing exchange quotes")
        print(
            f"PASS okx-option-surface: {len(quoted)} live exchange IV observations; "
            "no interpolation or synthetic quotes"
        )
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, RuntimeError) as error:
        failures.append(("okx-option-surface", str(error)))
        print(f"FAIL okx-option-surface: {error}")

    try:
        request = Request(BASE + "/api/overview")
        try:
            with urlopen(request, timeout=15) as response:
                private_status = response.status
        except HTTPError as error:
            private_status = error.code
        if private_status not in (401, 403):
            failures.append(("mini-app-auth", f"unauthenticated API returned HTTP {private_status}, expected 401/403"))
        else:
            print(f"PASS mini-app-auth: unauthenticated access denied ({private_status})")
    except (URLError, TimeoutError) as error:
        failures.append(("mini-app-auth", str(error)))

    try:
        request = Request(BASE + "/api/account/okx")
        try:
            with urlopen(request, timeout=15) as response:
                account_status = response.status
        except HTTPError as error:
            account_status = error.code
        if account_status not in (401, 403):
            failures.append(("okx-account-auth", f"unauthenticated account API returned HTTP {account_status}, expected 401/403"))
        else:
            print(f"PASS okx-account-auth: private account endpoint denied unauthenticated access ({account_status})")
    except (URLError, TimeoutError) as error:
        failures.append(("okx-account-auth", str(error)))

    try:
        request = Request(BASE + "/paper/sessions")
        try:
            with urlopen(request, timeout=15) as response:
                paper_status = response.status
        except HTTPError as error:
            paper_status = error.code
        if paper_status not in (403, 410):
            failures.append(("paper-route", f"legacy paper endpoint returned HTTP {paper_status}, expected blocked/disabled (403 or 410)"))
        else:
            print(f"PASS paper-route: simulated trading endpoint is inaccessible ({paper_status})")
    except (URLError, TimeoutError) as error:
        failures.append(("paper-route", str(error)))

    if failures:
        print("\nLive smoke failures:")
        for name, reason in failures:
            print(f"- {name}: {reason}")
        return 1
    print("\nAll live smoke checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
