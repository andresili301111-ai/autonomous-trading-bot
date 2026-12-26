"""Read-only public OHLCV adapters for exchanges verified from Cloudflare Workers."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import quote

INTERVAL_SECONDS = {
    "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
    "1h": 3600, "4h": 14400, "1d": 86400,
}
SUPPORTED_EXCHANGES = (
    "kraken", "coinbase", "mexc", "kucoin", "bitstamp", "gemini", "cryptocom",
)


def _native(value):
    return value.to_py() if hasattr(value, "to_py") else value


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


def _normalized_bar(timestamp, open_price, high, low, close, volume, unit="ms"):
    ts = _timestamp_ms(timestamp, unit)
    return {
        "timestamp": datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat(),
        "open": str(Decimal(str(open_price))),
        "high": str(Decimal(str(high))),
        "low": str(Decimal(str(low))),
        "close": str(Decimal(str(close))),
        "volume": str(Decimal(str(volume))),
    }


def _bar(row, values, unit="ms"):
    return _normalized_bar(
        row[0], row[values[0]], row[values[1]], row[values[2]],
        row[values[3]], row[values[4]], unit,
    )


def _interval_for(exchange: str, interval: str) -> str:
    mapping = {
        "kraken": {"1m":"1","5m":"5","15m":"15","30m":"30","1h":"60","4h":"240","1d":"1440"},
        "coinbase": {"1m":"60","5m":"300","15m":"900","1h":"3600","1d":"86400"},
        "mexc": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","4h":"4h","1d":"1d"},
        "kucoin": {"1m":"1min","5m":"5min","15m":"15min","30m":"30min","1h":"1hour","4h":"4hour","1d":"1day"},
        "bitstamp": {"1m":"60","5m":"300","15m":"900","30m":"1800","1h":"3600","4h":"14400","1d":"86400"},
        "gemini": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","1d":"1d"},
        "cryptocom": {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1h","4h":"4h","1d":"1D"},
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
    if exchange == "kraken":
        pair = compact.replace("BTC", "XBT", 1) if compact.startswith("BTC") else compact
        url = f"https://api.kraken.com/0/public/OHLC?pair={quote(pair, safe='')}&interval={iv}"
    elif exchange == "coinbase":
        url = f"https://api.exchange.coinbase.com/products/{encoded}/candles?granularity={iv}"
    elif exchange == "mexc":
        url = f"https://api.mexc.com/api/v3/klines?symbol={compact}&interval={iv}&limit={limit}"
    elif exchange == "kucoin":
        url = f"https://api.kucoin.com/api/v1/market/candles?symbol={encoded}&type={iv}"
    elif exchange == "bitstamp":
        pair = compact.lower()
        url = f"https://www.bitstamp.net/api/v2/ohlc/{pair}/?step={iv}&limit={limit}&exclude_current_candle=true"
    elif exchange == "gemini":
        url = f"https://api.gemini.com/v2/candles/{compact}/{iv}"
    else:
        pair = dashed.replace("-", "_")
        instrument = quote(pair, safe="_")
        url = (
            "https://api.crypto.com/exchange/v1/public/get-candlestick"
            f"?instrument_name={instrument}&timeframe={iv}&count={limit}"
        )

    response = await fetcher(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (compatible; AutonomousTradingBot/1.0)",
        },
    )
    if not response.ok:
        try:
            detail = (await response.text())[:240]
        except Exception:
            detail = "response body unavailable"
        raise RuntimeError(
            f"{exchange} public market-data API returned HTTP {response.status}: {detail}"
        )
    payload = _native(await response.json())
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    duration_ms = INTERVAL_SECONDS[interval] * 1000
    candles = []

    if exchange == "kraken":
        if payload.get("error"):
            raise RuntimeError(f"Kraken rejected market-data request: {payload['error']}")
        result = payload.get("result", {})
        pair_key = next((key for key in result if key != "last"), None)
        rows = result.get(pair_key, []) if pair_key else []
        for row in rows[:-1]:
            if int(row[0]) * 1000 + duration_ms <= now_ms:
                candles.append(_normalized_bar(row[0], row[1], row[2], row[3], row[4], row[6], "s"))
    elif exchange == "coinbase":
        for row in payload:
            if int(row[0]) * 1000 + duration_ms <= now_ms:
                candles.append(_bar(row, (3, 2, 1, 4, 5), "s"))
    elif exchange == "mexc":
        for row in payload:
            if int(row[6]) < now_ms:
                candles.append(_bar(row, (1, 2, 3, 4, 5)))
    elif exchange == "kucoin":
        if str(payload.get("code", "0")) != "200000":
            raise RuntimeError(f"KuCoin rejected market-data request: {payload.get('msg', 'unknown error')}")
        for row in payload.get("data", []):
            if int(row[0]) * 1000 + duration_ms <= now_ms:
                candles.append(_normalized_bar(row[0], row[1], row[3], row[4], row[2], row[5], "s"))
    elif exchange == "bitstamp":
        rows = payload.get("data", {}).get("ohlc", [])
        for row in rows:
            if int(row["timestamp"]) * 1000 + duration_ms <= now_ms:
                candles.append(_normalized_bar(
                    row["timestamp"], row["open"], row["high"], row["low"],
                    row["close"], row["volume"], "s",
                ))
    elif exchange == "gemini":
        for row in payload:
            if int(row[0]) + duration_ms <= now_ms:
                candles.append(_bar(row, (1, 2, 3, 4, 5)))
    else:
        if int(payload.get("code", -1)) != 0:
            raise RuntimeError(f"Crypto.com rejected market-data request: {payload.get('message', 'unknown error')}")
        for row in payload.get("result", {}).get("data", []):
            if int(row["t"]) + duration_ms <= now_ms:
                candles.append(_normalized_bar(
                    row["t"], row["o"], row["h"], row["l"], row["c"], row["v"],
                ))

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
