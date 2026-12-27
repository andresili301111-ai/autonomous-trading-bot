"""Read-only public OHLCV adapters for major spot exchanges.

Every adapter calls the exchange's real public REST API. No fabricated candles,
synthetic fills, exchange credentials, or order endpoints are present here.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import quote

INTERVAL_SECONDS = {
    "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
    "1h": 3600, "4h": 14400, "1d": 86400,
}
SUPPORTED_EXCHANGES = (
    "okx", "kraken", "coinbase", "mexc", "kucoin",
    "bitstamp", "gemini", "cryptocom", "gateio", "bitfinex",
)


def _native(value):
    if hasattr(value, "to_py"):
        return value.to_py()
    return value


def _compact_symbol(symbol: str) -> str:
    return symbol.upper().replace("/", "").replace("-", "").replace("_", "")


def _dash_symbol(symbol: str) -> str:
    raw = symbol.upper().replace("/", "-").replace("_", "-")
    if "-" in raw:
        return raw
    for quote_asset in ("USDT", "USDC", "USD", "EUR", "BTC", "ETH", "GBP"):
        if raw.endswith(quote_asset) and len(raw) > len(quote_asset):
            return raw[:-len(quote_asset)] + "-" + quote_asset
    raise ValueError("symbol must include a recognized quote asset")


def _timestamp_ms(value, unit="ms") -> int:
    result = int(value)
    return result * 1000 if unit == "s" else result


def _bar(symbol: str, row, timestamp_index: int, values: tuple[int, int, int, int, int], unit="ms"):
    ts = _timestamp_ms(row[timestamp_index], unit)
    return {
        "timestamp": datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat(),
        "open": str(Decimal(str(row[values[0]]))),
        "high": str(Decimal(str(row[values[1]]))),
        "low": str(Decimal(str(row[values[2]]))),
        "close": str(Decimal(str(row[values[3]]))),
        "volume": str(Decimal(str(row[values[4]]))),
    }


def _interval_for(exchange: str, interval: str) -> str:
    mapping = {
        "okx": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1H","4h":"4H","1d":"1Dutc"},
        "kraken": {"1m":"1","5m":"5","15m":"15","30m":"30","1h":"60","4h":"240","1d":"1440"},
        "coinbase": {"1m":"60","5m":"300","15m":"900","1h":"3600","1d":"86400"},
        "mexc": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","4h":"4h","1d":"1d"},
        "kucoin": {"1m":"1min","5m":"5min","15m":"15min","30m":"30min","1h":"1hour","4h":"4hour","1d":"1day"},
        "bitstamp": {"1m":"60","5m":"300","15m":"900","30m":"1800","1h":"3600","4h":"14400","1d":"86400"},
        "gemini": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","1d":"1d"},
        "cryptocom": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","4h":"4h","1d":"1D"},
        "gateio": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","4h":"4h","1d":"1d"},
        "bitfinex": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","4h":"4h","1d":"1D"},
    }
    try:
        return mapping[exchange][interval]
    except KeyError as error:
        raise ValueError(f"{exchange} does not support interval {interval}") from error


async def fetch_exchange_klines(
    exchange: str, symbol: str, interval: str = "1m", limit: int = 100, *, fetcher=None
) -> dict:
    exchange = exchange.lower().strip()
    if exchange not in SUPPORTED_EXCHANGES:
        raise ValueError(f"unsupported exchange; choose one of: {', '.join(SUPPORTED_EXCHANGES)}")
    if interval not in INTERVAL_SECONDS:
        raise ValueError("unsupported interval; choose 1m, 5m, 15m, 30m, 1h, 4h or 1d")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("limit must be an integer from 1 to 500")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol is required")
    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    compact = _compact_symbol(symbol)
    dashed = _dash_symbol(symbol)
    encoded = quote(dashed, safe="-")
    iv = _interval_for(exchange, interval)
    if exchange == "okx":
        path = f"/api/v5/market/candles?instId={encoded}&bar={iv}&limit={min(limit,300)}"
        urls = [f"https://{host}{path}" for host in ("eea.okx.com", "openapi.okx.com", "www.okx.com", "aws.okx.com")]
    elif exchange == "kraken":
        pair = compact.replace("BTC", "XBT", 1) if compact.startswith("BTC") else compact
        path = f"/0/public/OHLC?pair={quote(pair, safe='')}&interval={iv}"
        urls = [f"https://api.kraken.com{path}"]
    elif exchange == "coinbase":
        path = f"/products/{encoded}/candles?granularity={iv}"
        urls = [f"https://api.exchange.coinbase.com{path}"]
    elif exchange == "mexc":
        path = f"/api/v3/klines?symbol={compact}&interval={iv}&limit={limit}"
        urls = [f"https://api.mexc.com{path}"]
    elif exchange == "kucoin":
        path = f"/api/v1/market/candles?symbol={encoded}&type={iv}"
        urls = [f"https://api.kucoin.com{path}"]
    elif exchange == "bitstamp":
        pair = compact.lower()
        path = f"/api/v2/ohlc/{pair}/?step={iv}&limit={limit}&exclude_current_candle=true"
        urls = [f"https://www.bitstamp.net{path}"]
    elif exchange == "gemini":
        path = f"/v2/candles/{compact}/{iv}"
        urls = [f"https://api.gemini.com{path}"]
    elif exchange == "cryptocom":
        pair = dashed.replace("-", "_")
        path = f"/exchange/v1/public/get-candlestick?instrument_name={quote(pair, safe='_')}&timeframe={iv}&count={limit}"
        urls = [f"https://api.crypto.com{path}"]
    elif exchange == "gateio":
        pair = dashed.replace("-", "_")
        path = f"/api/v4/spot/candlesticks?currency_pair={quote(pair, safe='_')}&interval={iv}&limit={limit}"
        urls = [f"https://api.gateio.ws{path}"]
    else:
        path = f"/v2/candles/trade:{iv}:t{compact}/hist?limit={limit}&sort=-1"
        urls = [f"https://api-pub.bitfinex.com{path}"]

    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; AutonomousTradingBot/1.0)",
    }
    response = None
    url = urls[0]
    last_error = "no exchange endpoint attempted"
    for candidate in urls:
        for attempt in range(3):
            try:
                candidate_response = await fetcher(candidate, headers=headers)
            except Exception as error:
                last_error = str(error)[:240]
                break
            if candidate_response.ok:
                response = candidate_response
                url = candidate
                break
            try:
                detail = (await candidate_response.text())[:180]
            except Exception:
                detail = "response body unavailable"
            last_error = f"HTTP {candidate_response.status}: {detail}"
            if candidate_response.status == 429 and attempt < 2:
                await asyncio.sleep(1 + attempt * 2)
                continue
            break
        if response is not None:
            break
    if response is None:
        raise RuntimeError(f"{exchange} public market-data API unavailable: {last_error}")
    payload = _native(await response.json())
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    duration_ms = INTERVAL_SECONDS[interval] * 1000
    candles = []

    if exchange == "mexc":
        rows = _native(payload)
        for row in rows:
            if int(row[6]) < now_ms:
                candles.append(_bar(symbol, row, 0, (1, 2, 3, 4, 5)))
    elif exchange == "okx":
        if payload.get("code") != "0":
            raise RuntimeError(f"OKX rejected market-data request: {payload.get('msg', 'unknown error')}")
        for row in payload.get("data", []):
            if len(row) > 8 and row[8] == "1" and int(row[0]) + duration_ms <= now_ms:
                candles.append(_bar(symbol, row, 0, (1, 2, 3, 4, 5)))
    elif exchange == "kraken":
        if payload.get("error"):
            raise RuntimeError(f"Kraken rejected market-data request: {payload['error']}")
        result = payload.get("result", {})
        pair_key = next((key for key in result if key != "last"), None)
        rows = result.get(pair_key, []) if pair_key else []
        # Kraken's final row is the currently forming candle, so discard it.
        for row in rows[:-1]:
            if int(row[0]) * 1000 + duration_ms <= now_ms:
                candles.append(_bar(symbol, row, 0, (1, 2, 3, 4, 6), "s"))
    elif exchange == "coinbase":
        for row in payload:
            if int(row[0]) * 1000 + duration_ms <= now_ms:
                # Coinbase Exchange schema: [time, low, high, open, close, volume].
                candles.append(_bar(symbol, row, 0, (3, 2, 1, 4, 5), "s"))
    elif exchange == "kucoin":
        if str(payload.get("code", "0")) != "200000":
            raise RuntimeError(f"KuCoin rejected market-data request: {payload.get('msg', 'unknown error')}")
        for row in payload.get("data", []):
            if int(row[0]) * 1000 + duration_ms <= now_ms:
                # KuCoin schema: [time, open, close, high, low, volume, turnover].
                normalized = [row[0], row[1], row[3], row[4], row[2], row[5]]
                candles.append(_bar(symbol, normalized, 0, (1, 2, 3, 4, 5), "s"))
    elif exchange == "bitstamp":
        for row in payload.get("data", {}).get("ohlc", []):
            if int(row["timestamp"]) * 1000 + duration_ms <= now_ms:
                normalized = [row["timestamp"], row["open"], row["high"], row["low"], row["close"], row["volume"]]
                candles.append(_bar(symbol, normalized, 0, (1, 2, 3, 4, 5), "s"))
    elif exchange == "gemini":
        for row in payload:
            if int(row[0]) + duration_ms <= now_ms:
                candles.append(_bar(symbol, row, 0, (1, 2, 3, 4, 5)))
    elif exchange == "cryptocom":
        if int(payload.get("code", -1)) != 0:
            raise RuntimeError(f"Crypto.com rejected market-data request: {payload.get('message', 'unknown error')}")
        for row in payload.get("result", {}).get("data", []):
            if int(row["t"]) + duration_ms <= now_ms:
                normalized = [row["t"], row["o"], row["h"], row["l"], row["c"], row["v"]]
                candles.append(_bar(symbol, normalized, 0, (1, 2, 3, 4, 5)))
    elif exchange == "gateio":
        for row in payload:
            if len(row) >= 8:
                closed = str(row[7]).lower() == "true"
                volume = row[6]
            elif len(row) == 7:
                closed = str(row[6]).lower() == "true"
                volume = row[1]
            else:
                continue
            if closed and int(row[0]) * 1000 + duration_ms <= now_ms:
                # Gate.io: timestamp, quote volume, close, high, low, open,
                # optional base volume, and closed flag.
                normalized = [row[0], row[5], row[3], row[4], row[2], volume]
                candles.append(_bar(symbol, normalized, 0, (1, 2, 3, 4, 5), "s"))
    elif exchange == "bitfinex":
        for row in payload:
            if int(row[0]) + duration_ms <= now_ms:
                # Bitfinex: [MTS, OPEN, CLOSE, HIGH, LOW, VOLUME].
                normalized = [row[0], row[1], row[3], row[4], row[2], row[5]]
                candles.append(_bar(symbol, normalized, 0, (1, 2, 3, 4, 5)))


    candles.sort(key=lambda item: item["timestamp"])
    candles = candles[-limit:]
    if not candles:
        raise RuntimeError(f"{exchange} returned no completed candles for {symbol} {interval}")
    return {
        "exchange": exchange,
        "symbol": symbol.upper(),
        "interval": interval,
        "count": len(candles),
        "data_timestamp": datetime.now(timezone.utc).isoformat(),
        "candles": candles,
        "source": url.split("?", 1)[0],
        "data_mode": "live_public_exchange_api",
    }
