"""Download public Bybit Spot candles and run the deterministic intraday backtest.

No API key is used. This is a historical research utility, not a trading client.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from autotrader.contracts import Bar
from autotrader.intraday import IntradayRiskPolicy
from autotrader.intraday_backtest import IntradayBacktestConfig, IntradayBacktestEngine

API_BASES = (
    "https://api.bybit.eu",
    "https://api-demo.bybit.com",
    "https://api.bytick.eu",
    "https://api.bybit.com",
    "https://api.bytick.com",
)
API_BASE_USED: str | None = None
BINANCE_API_BASES = (
    "https://data-api.binance.vision",
    "https://api.binance.com",
    "https://api1.binance.com",
)
BINANCE_API_BASE_USED: str | None = None
API_REQUEST_TIMEOUT_SECONDS = 10
INTERVAL_MS = {"15": 15 * 60 * 1000, "60": 60 * 60 * 1000}


class BybitEndpointUnavailable(RuntimeError):
    """Raised when every configured public Bybit REST host is unreachable."""


def request_json(path: str, params: dict[str, str]) -> dict:
    global API_BASE_USED
    override = os.getenv("BYBIT_API_BASE", "").strip().rstrip("/")
    preferred = [override] if override else []
    if API_BASE_USED and API_BASE_USED not in preferred:
        preferred.append(API_BASE_USED)
    bases = tuple(dict.fromkeys(preferred + list(API_BASES)))
    failures: list[str] = []
    query = urlencode(params)
    for base in bases:
        url = f"{base}{path}?{query}"
        request = Request(url, headers={"User-Agent": "autonomous-trading-bot-research/1.0"})
        try:
            with urlopen(request, timeout=API_REQUEST_TIMEOUT_SECONDS) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            failures.append(f"{base}: HTTP {error.code}")
            if error.code not in {403, 404, 429, 451, 500, 502, 503, 504}:
                raise
            continue
        except URLError as error:
            failures.append(f"{base}: {error.reason}")
            continue
        if payload.get("retCode") != 0:
            raise RuntimeError(
                f"Bybit API error {payload.get('retCode')}: {payload.get('retMsg', 'unknown')}"
            )
        API_BASE_USED = base
        return payload
    raise BybitEndpointUnavailable(
        "All configured Bybit public API endpoints failed: " + "; ".join(failures)
    )


def fetch_server_time_ms() -> int:
    payload = request_json("/v5/market/time", {})
    result = payload.get("result", {})
    if result.get("timeNano"):
        return int(result["timeNano"]) // 1_000_000
    if result.get("timeSecond"):
        return int(result["timeSecond"]) * 1000
    raise RuntimeError("Bybit server-time response did not contain a timestamp")


def fetch_instrument(symbol: str) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    payload = request_json(
        "/v5/market/instruments-info",
        {"category": "spot", "symbol": symbol},
    )
    items = payload.get("result", {}).get("list", [])
    if not items:
        raise RuntimeError(f"Bybit has no Spot instrument metadata for {symbol}")
    instrument = items[0]
    if instrument.get("status") != "Trading":
        raise RuntimeError(f"{symbol} is not in Trading status on Bybit Spot")
    price_filter = instrument.get("priceFilter", {})
    lot_filter = instrument.get("lotSizeFilter", {})
    try:
        tick_size = Decimal(str(price_filter["tickSize"]))
        quantity_step = Decimal(str(lot_filter["qtyStep"]))
        minimum_quantity = Decimal(str(lot_filter["minOrderQty"]))
        minimum_notional = Decimal(str(lot_filter.get("minOrderAmt", "5")))
    except (KeyError, ArithmeticError, ValueError) as error:
        raise RuntimeError(f"Incomplete Spot filters for {symbol}") from error
    return tick_size, quantity_step, minimum_quantity, minimum_notional


def fetch_klines(
    symbol: str,
    interval: str,
    start_ms: int,
    end_ms: int,
    *,
    now_ms: int,
) -> list[Bar]:
    interval_ms = INTERVAL_MS[interval]
    rows_by_open: dict[int, list[str]] = {}
    cursor = start_ms
    while cursor < end_ms:
        page_end = min(end_ms - 1, cursor + interval_ms * 999)
        payload = request_json(
            "/v5/market/kline",
            {
                "category": "spot",
                "symbol": symbol,
                "interval": interval,
                "start": str(cursor),
                "end": str(page_end),
                "limit": "1000",
            },
        )
        rows = payload.get("result", {}).get("list", [])
        if not rows:
            break
        page_open_times: list[int] = []
        for row in rows:
            open_ms = int(row[0])
            close_ms = open_ms + interval_ms
            page_open_times.append(open_ms)
            if start_ms <= open_ms < end_ms and close_ms <= min(end_ms, now_ms):
                rows_by_open[open_ms] = row
        if not page_open_times:
            break
        next_cursor = max(page_open_times) + interval_ms
        if next_cursor <= cursor:
            raise RuntimeError("Bybit pagination did not advance")
        cursor = next_cursor
        time.sleep(0.12)

    bars: list[Bar] = []
    for open_ms, row in sorted(rows_by_open.items()):
        close_ms = open_ms + interval_ms
        bars.append(
            Bar(
                symbol=symbol,
                timestamp=datetime.fromtimestamp(close_ms // 1000, tz=timezone.utc),
                open=Decimal(str(row[1])),
                high=Decimal(str(row[2])),
                low=Decimal(str(row[3])),
                close=Decimal(str(row[4])),
                volume=Decimal(str(row[5])),
            )
        )
    return bars


def binance_request_json(path: str, params: dict[str, str]) -> Any:
    global BINANCE_API_BASE_USED
    override = os.getenv("BINANCE_API_BASE", "").strip().rstrip("/")
    preferred = [override] if override else []
    if BINANCE_API_BASE_USED and BINANCE_API_BASE_USED not in preferred:
        preferred.append(BINANCE_API_BASE_USED)
    bases = tuple(dict.fromkeys(preferred + list(BINANCE_API_BASES)))
    failures: list[str] = []
    query = urlencode(params)
    for base in bases:
        url = f"{base}{path}?{query}"
        request = Request(url, headers={"User-Agent": "autonomous-trading-bot-research/1.0"})
        try:
            with urlopen(request, timeout=API_REQUEST_TIMEOUT_SECONDS) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            failures.append(f"{base}: HTTP {error.code}")
            if error.code not in {403, 429, 451, 500, 502, 503, 504}:
                raise
            continue
        except URLError as error:
            failures.append(f"{base}: {error.reason}")
            continue
        if isinstance(payload, dict) and payload.get("code", 0) not in (0, None):
            raise RuntimeError(
                f"Binance API error {payload.get('code')}: {payload.get('msg', 'unknown')}"
            )
        BINANCE_API_BASE_USED = base
        return payload
    raise RuntimeError(
        "All configured Binance public API endpoints failed: " + "; ".join(failures)
    )


def fetch_binance_server_time_ms() -> int:
    # GitHub-hosted runners use synchronized UTC clocks; the market-data-only
    # Binance host does not need to expose the general server-time endpoint.
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def fetch_binance_instrument(
    symbol: str,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    payload = binance_request_json("/api/v3/exchangeInfo", {"symbol": symbol})
    symbols = payload.get("symbols", [])
    instrument = next((item for item in symbols if item.get("symbol") == symbol), None)
    if not instrument or instrument.get("status") != "TRADING":
        raise RuntimeError(f"{symbol} is not trading on Binance Spot")
    filters = {item["filterType"]: item for item in instrument.get("filters", [])}
    try:
        tick_size = Decimal(str(filters["PRICE_FILTER"]["tickSize"]))
        lot_filter = filters["LOT_SIZE"]
        quantity_step = Decimal(str(lot_filter["stepSize"]))
        minimum_quantity = Decimal(str(lot_filter["minQty"]))
        notional_filter = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
        minimum_notional = Decimal(str(notional_filter.get("minNotional", "5")))
    except (KeyError, ArithmeticError, ValueError) as error:
        raise RuntimeError(f"Incomplete Binance Spot filters for {symbol}") from error
    return tick_size, quantity_step, minimum_quantity, minimum_notional


def fetch_binance_klines(
    symbol: str,
    interval: str,
    start_ms: int,
    end_ms: int,
    *,
    now_ms: int,
) -> list[Bar]:
    interval_ms = INTERVAL_MS[interval]
    api_interval = {"15": "15m", "60": "1h"}[interval]
    rows_by_open: dict[int, list[Any]] = {}
    cursor = start_ms
    while cursor < end_ms:
        page_end = min(end_ms - 1, cursor + interval_ms * 999)
        rows = binance_request_json(
            "/api/v3/klines",
            {
                "symbol": symbol,
                "interval": api_interval,
                "startTime": str(cursor),
                "endTime": str(page_end),
                "limit": "1000",
            },
        )
        if not isinstance(rows, list):
            raise TypeError("Binance kline endpoint returned an unexpected payload")
        if not rows:
            break
        page_open_times: list[int] = []
        for row in rows:
            open_ms = int(row[0])
            close_ms = int(row[6])
            page_open_times.append(open_ms)
            if start_ms <= open_ms < end_ms and close_ms <= min(end_ms, now_ms):
                rows_by_open[open_ms] = row
        if not page_open_times:
            break
        next_cursor = max(page_open_times) + interval_ms
        if next_cursor <= cursor:
            raise RuntimeError("Binance kline pagination did not advance")
        cursor = next_cursor
        time.sleep(0.12)

    return [
        Bar(
            symbol=symbol,
            timestamp=datetime.fromtimestamp(int(row[6]) / 1000, tz=timezone.utc),
            open=Decimal(str(row[1])),
            high=Decimal(str(row[2])),
            low=Decimal(str(row[3])),
            close=Decimal(str(row[4])),
            volume=Decimal(str(row[5])),
        )
        for _, row in sorted(rows_by_open.items())
    ]


def fetch_binance_data(
    symbol: str, days: int
) -> tuple[int, Decimal, Decimal, Decimal, Decimal, list[Bar], list[Bar]]:
    now_ms = fetch_binance_server_time_ms()
    start_ms = now_ms - days * 24 * 60 * 60 * 1000
    tick_size, quantity_step, minimum_quantity, minimum_notional = (
        fetch_binance_instrument(symbol)
    )
    bars_15m = fetch_binance_klines(symbol, "15", start_ms, now_ms, now_ms=now_ms)
    bars_1h = fetch_binance_klines(symbol, "60", start_ms, now_ms, now_ms=now_ms)
    return (
        now_ms, tick_size, quantity_step, minimum_quantity, minimum_notional,
        bars_15m, bars_1h,
    )


def fetch_bybit_data(
    symbol: str, days: int
) -> tuple[int, Decimal, Decimal, Decimal, Decimal, list[Bar], list[Bar]]:
    now_ms = fetch_server_time_ms()
    start_ms = now_ms - days * 24 * 60 * 60 * 1000
    tick_size, quantity_step, minimum_quantity, minimum_notional = fetch_instrument(symbol)
    bars_15m = fetch_klines(symbol, "15", start_ms, now_ms, now_ms=now_ms)
    bars_1h = fetch_klines(symbol, "60", start_ms, now_ms, now_ms=now_ms)
    return (
        now_ms, tick_size, quantity_step, minimum_quantity, minimum_notional,
        bars_15m, bars_1h,
    )


def validate_contiguous(bars: list[Bar], interval: str) -> None:
    expected_ms = INTERVAL_MS[interval]
    for previous, current in pairwise(bars):
        elapsed_ms = int((current.timestamp - previous.timestamp).total_seconds() * 1000)
        if elapsed_ms != expected_ms:
            raise RuntimeError(
                f"Missing or duplicated {interval}m candle between "
                f"{previous.timestamp.isoformat()} and {current.timestamp.isoformat()}"
            )


def decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def run(args: argparse.Namespace) -> dict:
    symbol = args.symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{5,20}", symbol) or not symbol.endswith("USDT"):
        raise ValueError("symbol must be a valid USDT-quoted Spot pair")
    if args.days < 30 or args.days > 730:
        raise ValueError("days must be between 30 and 730")

    source = args.source
    fallback_reason = None
    if source == "binance":
        data = fetch_binance_data(symbol, args.days)
        market = "Binance Spot (research proxy)"
        api_base = BINANCE_API_BASE_USED
    else:
        try:
            data = fetch_bybit_data(symbol, args.days)
            market = "Bybit Spot"
            api_base = API_BASE_USED
            source = "bybit"
        except BybitEndpointUnavailable as error:
            if source == "bybit":
                raise
            fallback_reason = str(error)
            data = fetch_binance_data(symbol, args.days)
            market = "Binance Spot (research proxy; Bybit endpoints blocked)"
            api_base = BINANCE_API_BASE_USED
            source = "binance"

    (
        _, tick_size, quantity_step, minimum_quantity, minimum_notional,
        bars_15m, bars_1h,
    ) = data
    if len(bars_15m) < 500 or len(bars_1h) < 54:
        raise RuntimeError(
            f"Not enough completed candles: 15m={len(bars_15m)}, 1h={len(bars_1h)}"
        )
    validate_contiguous(bars_15m, "15")
    validate_contiguous(bars_1h, "60")

    initial_equity = Decimal(args.initial_equity)
    fee_rate = Decimal(args.fee_rate)
    slippage_rate = Decimal(args.slippage_rate)
    order_budget = Decimal(args.order_budget)
    if not Decimal(5) <= order_budget <= Decimal(25):
        raise ValueError("order budget must be between 5 and 25 USDT")
    risk_policy = IntradayRiskPolicy(
        risk_fraction=Decimal("0.0025"),
        max_daily_loss_fraction=Decimal("0.01"),
        max_drawdown_fraction=Decimal("0.05"),
        max_margin_allocation_fraction=Decimal("0.25"),
        max_leverage=Decimal(1),
        max_trades_per_day=4,
        max_open_positions=1,
        max_holding_bars=12,
    )
    backtest_config = IntradayBacktestConfig(
        initial_equity=initial_equity,
        fee_rate=fee_rate,
        slippage_rate=slippage_rate,
        lot_step=quantity_step,
        tick_size=tick_size,
        max_order_notional=order_budget,
        min_quantity=minimum_quantity,
        min_notional=minimum_notional,
        risk_policy=risk_policy,
        max_participation_rate=Decimal("0.01"),
    )
    result = IntradayBacktestEngine(backtest_config).run(bars_15m, bars_1h)
    metrics = result.metrics
    grouped: dict[str, dict[str, Any]] = {}
    exit_groups: dict[str, dict[str, Any]] = {}
    total_gross_pnl = Decimal(0)
    total_fees = Decimal(0)
    total_hold_minutes = Decimal(0)
    for trade in result.trades:
        hold_minutes = Decimal(
            str((trade.exit_timestamp - trade.entry_timestamp).total_seconds())
        ) / Decimal(60)
        total_gross_pnl += trade.gross_pnl
        total_fees += trade.fees
        total_hold_minutes += hold_minutes
        bucket = grouped.setdefault(
            trade.strategy_id.value,
            {
                "trades": 0, "wins": 0, "losses": 0,
                "net_profit": Decimal(0), "gross_pnl": Decimal(0),
                "fees": Decimal(0), "hold_minutes": Decimal(0),
                "gross_wins": Decimal(0), "gross_losses": Decimal(0),
                "exit_reasons": {},
            },
        )
        bucket["trades"] += 1
        bucket["net_profit"] += trade.net_pnl
        bucket["gross_pnl"] += trade.gross_pnl
        bucket["fees"] += trade.fees
        bucket["hold_minutes"] += hold_minutes
        if trade.net_pnl > 0:
            bucket["wins"] += 1
            bucket["gross_wins"] += trade.net_pnl
        elif trade.net_pnl < 0:
            bucket["losses"] += 1
            bucket["gross_losses"] += trade.net_pnl
        reason_bucket = bucket["exit_reasons"].setdefault(
            trade.exit_reason, {"trades": 0, "net_profit": Decimal(0)}
        )
        reason_bucket["trades"] += 1
        reason_bucket["net_profit"] += trade.net_pnl
        global_reason = exit_groups.setdefault(
            trade.exit_reason, {"trades": 0, "net_profit": Decimal(0)}
        )
        global_reason["trades"] += 1
        global_reason["net_profit"] += trade.net_pnl

    strategy_breakdown = {}
    for strategy_id, bucket in grouped.items():
        trade_count = int(bucket["trades"])
        gross_losses = abs(Decimal(bucket["gross_losses"]))
        strategy_breakdown[strategy_id] = {
            "trades": trade_count,
            "wins": int(bucket["wins"]),
            "losses": int(bucket["losses"]),
            "win_rate": decimal_text(Decimal(int(bucket["wins"])) / Decimal(trade_count)),
            "gross_pnl_after_slippage_before_fees": decimal_text(bucket["gross_pnl"]),
            "fees": decimal_text(bucket["fees"]),
            "net_profit": decimal_text(bucket["net_profit"]),
            "average_holding_minutes": decimal_text(
                Decimal(bucket["hold_minutes"]) / Decimal(trade_count)
            ),
            "exit_reasons": {
                reason: {
                    "trades": int(reason_data["trades"]),
                    "net_profit": decimal_text(reason_data["net_profit"]),
                }
                for reason, reason_data in bucket["exit_reasons"].items()
            },
            "profit_factor": decimal_text(
                Decimal(bucket["gross_wins"]) / gross_losses if gross_losses > 0 else None
            ),
        }
    report = {
        "symbol": symbol,
        "market": market,
        "data_source": source,
        "api_base": api_base,
        "period_days_requested": args.days,
        "first_15m_close_utc": bars_15m[0].timestamp.isoformat(),
        "last_15m_close_utc": bars_15m[-1].timestamp.isoformat(),
        "bars_15m": len(bars_15m),
        "bars_1h": len(bars_1h),
        "instrument_filters": {
            "tick_size": decimal_text(tick_size),
            "quantity_step": decimal_text(quantity_step),
            "minimum_quantity": decimal_text(minimum_quantity),
            "minimum_notional": decimal_text(minimum_notional),
        },
        "assumptions": {
            "initial_equity": decimal_text(initial_equity),
            "maximum_order_notional": decimal_text(order_budget),
            "taker_fee_per_side": decimal_text(fee_rate),
            "slippage_per_side": decimal_text(slippage_rate),
            "volume_participation_cap": "1%",
            "risk_per_trade": "0.25%",
            "daily_loss_limit": "1%",
            "max_drawdown_limit": "5%",
            "max_holding": "12 x 15m bars",
        },
        "strategy_breakdown": strategy_breakdown,
        "exit_reason_breakdown": {
            reason: {
                "trades": int(bucket["trades"]),
                "net_profit": decimal_text(bucket["net_profit"]),
            }
            for reason, bucket in exit_groups.items()
        },
        "cost_summary": {
            "gross_pnl_after_slippage_before_fees": decimal_text(total_gross_pnl),
            "total_fees": decimal_text(total_fees),
            "net_profit": decimal_text(metrics.net_profit),
            "average_holding_minutes": decimal_text(
                total_hold_minutes / Decimal(len(result.trades))
                if result.trades else Decimal(0)
            ),
        },
        "results": {
            "final_equity": decimal_text(metrics.final_equity),
            "net_profit": decimal_text(metrics.net_profit),
            "total_return": decimal_text(metrics.total_return),
            "max_drawdown": decimal_text(metrics.max_drawdown),
            "closed_trades": metrics.closed_trades,
            "winning_trades": metrics.winning_trades,
            "losing_trades": metrics.losing_trades,
            "win_rate": decimal_text(metrics.win_rate),
            "profit_factor": decimal_text(metrics.profit_factor),
            "expectancy_per_trade": decimal_text(metrics.expectancy),
            "unfilled_entry_signals": result.unfilled_entry_signals,
        },
        "limitations": [
            "Research simulation only; no orders were submitted.",
            "Spot-only. Futures, funding, liquidation and margin are not modeled.",
            "No order-book depth, queue priority, partial fills or market impact.",
            "Intrabar stop/target ambiguity is resolved conservatively as stop first.",
            "Historical performance is not a forecast or guarantee of future returns.",
        ],
    }
    if source == "binance":
        report["data_source_note"] = (
            "Binance Spot candles are a proxy for Bybit strategy research, not a "
            "Bybit execution test. Validate shortlisted strategies on Bybit Demo."
        )
    if fallback_reason:
        report["bybit_fallback_reason"] = fallback_reason
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--source", choices=("auto", "bybit", "binance"), default="auto")
    parser.add_argument("--days", type=int, default=180)
    parser.add_argument("--initial-equity", default="1000")
    parser.add_argument("--order-budget", default="25")
    parser.add_argument("--fee-rate", default="0.001")
    parser.add_argument("--slippage-rate", default="0.001")
    parser.add_argument("--output", default="reports/intraday-backtest.json")
    args = parser.parse_args()
    report = run(args)
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
