"""Read-only live smoke checks against the deployed Worker and real exchange APIs."""
from __future__ import annotations

import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://autonomous-trading-bot.fernjs44.workers.dev"
MARKETS = (
    ("binance", "BTCUSDT"),
    ("bybit", "BTCUSDT"),
    ("okx", "BTC-USDT"),
    ("kraken", "XBTUSD"),
    ("coinbase", "BTC-USD"),
    ("mexc", "BTCUSDT"),
    ("kucoin", "BTC-USDT"),
    ("bitstamp", "BTCUSD"),
    ("gemini", "BTCUSD"),
    ("cryptocom", "BTC-USDT"),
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
                and {"deribit_options", "okx_options"}.issubset(derivative_feeds)
            ):
                deployment_ready = True
                break
        except (HTTPError, URLError, TimeoutError, RuntimeError, ValueError):
            pass
        time.sleep(10)
    if not deployment_ready:
        raise RuntimeError("deployed Worker did not expose the expected ten-provider build within five minutes")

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
            status, payload = json_get(BASE + "/market-data/klines?" + query)
            if status != 200 or payload.get("ok") is not True:
                raise RuntimeError(f"HTTP {status}: {payload}")
            candles = payload.get("candles", [])
            if not candles:
                raise RuntimeError("exchange returned no completed candles")
            timestamps = [item["timestamp"] for item in candles]
            if timestamps != sorted(timestamps):
                raise RuntimeError("candles are not chronological")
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

    for kind in ("future", "option"):
        try:
            query = urlencode({"exchange": "deribit", "currency": "BTC", "kind": kind, "limit": 5})
            status, payload = json_get(BASE + "/derivatives/markets?" + query)
            markets = payload.get("markets", [])
            if status != 200 or payload.get("ok") is not True or not markets:
                raise RuntimeError(f"Deribit {kind} market discovery returned no live instruments: {payload}")
            if payload.get("data_mode") != "live_public_exchange_api":
                raise RuntimeError("Deribit response is not marked as live public exchange data")
            if any(not item.get("instrument", {}).get("instrument_name") for item in markets):
                raise RuntimeError("Deribit returned an instrument without its exchange name")
            print(f"PASS deribit-{kind}: {len(markets)} live public instruments")
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, RuntimeError) as error:
            failures.append((f"deribit-{kind}", str(error)))
            print(f"FAIL deribit-{kind}: {error}")

    for kind, family in (("future", "BTC-USD"), ("option", "BTC-USD"), ("perpetual", "BTC-USDT")):
        try:
            query = urlencode({"exchange": "okx", "kind": kind, "family": family, "limit": 5})
            status, payload = json_get(BASE + "/derivatives/markets?" + query)
            markets = payload.get("markets", [])
            if status != 200 or payload.get("ok") is not True or not markets:
                raise RuntimeError(f"OKX {kind} market discovery returned no live instruments: {payload}")
            if payload.get("data_mode") != "live_public_exchange_api":
                raise RuntimeError("OKX response is not marked as live public exchange data")
            if any(not item.get("instrument", {}).get("instId") for item in markets):
                raise RuntimeError("OKX returned an instrument without its exchange ID")
            print(f"PASS okx-{kind}: {len(markets)} live public instruments")
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, RuntimeError) as error:
            failures.append((f"okx-{kind}", str(error)))
            print(f"FAIL okx-{kind}: {error}")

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
