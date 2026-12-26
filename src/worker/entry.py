from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from workers import Response, WorkerEntrypoint

# Import the complete research core so it is included in the Python Worker bundle.
from autotrader import analytics, backtest, contracts, data, integrations, risk, strategies, walk_forward
from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar
from autotrader.strategies import MovingAverageCross


def _decimal(value: object, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise ValueError(f"{field} must be a valid decimal number") from error
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _json_safe(value: object) -> object:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def run_backtest_payload(payload: dict) -> dict:
    required = (
        "symbol", "bars", "fast_period", "slow_period", "quantity",
        "initial_cash", "fee_rate", "slippage_rate",
    )
    missing = [field for field in required if field not in payload]
    if missing:
        raise ValueError(f"missing required fields: {', '.join(missing)}")

    symbol = payload["symbol"]
    rows = payload["bars"]
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty string")
    if not isinstance(rows, list) or not rows:
        raise ValueError("bars must be a non-empty array")

    bars = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"bars[{index}] must be an object")
        try:
            timestamp = datetime.fromisoformat(
                str(row["timestamp"]).replace("Z", "+00:00")
            )
            bars.append(
                Bar(
                    symbol=symbol,
                    timestamp=timestamp,
                    open=_decimal(row["open"], f"bars[{index}].open"),
                    high=_decimal(row["high"], f"bars[{index}].high"),
                    low=_decimal(row["low"], f"bars[{index}].low"),
                    close=_decimal(row["close"], f"bars[{index}].close"),
                    volume=_decimal(row["volume"], f"bars[{index}].volume"),
                )
            )
        except KeyError as error:
            raise ValueError(f"bars[{index}] is missing {error.args[0]}") from error

    try:
        fast_period = int(payload["fast_period"])
        slow_period = int(payload["slow_period"])
    except (TypeError, ValueError) as error:
        raise ValueError("fast_period and slow_period must be integers") from error

    quantity = _decimal(payload["quantity"], "quantity")
    initial_cash = _decimal(payload["initial_cash"], "initial_cash")
    fee_rate = _decimal(payload["fee_rate"], "fee_rate")
    slippage_rate = _decimal(payload["slippage_rate"], "slippage_rate")

    strategy = MovingAverageCross(
        symbol=symbol,
        fast_period=fast_period,
        slow_period=slow_period,
        quantity=quantity,
    )
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=initial_cash,
            fee_rate=fee_rate,
            slippage_rate=slippage_rate,
        )
    ).run(strategy, bars)

    return {
        "mode": "research_backtest_only",
        "symbol": symbol,
        "bar_count": len(bars),
        "fill_count": len(result.fills),
        "pending_order_count": len(result.pending_orders),
        "metrics": _json_safe(asdict(result.metrics)),
        "trading_enabled": False,
    }


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        parsed = urlsplit(request.url)
        path = parsed.path
        method = request.method.upper()

        if path == "/health" and method == "GET":
            return Response.json({
                "ok": True,
                "service": "autonomous-trading-bot",
                "runtime": "cloudflare-python-workers",
                "research_core_loaded": True,
                "modules": [
                    "contracts", "data", "strategies", "backtest",
                    "risk", "analytics", "walk_forward", "integrations",
                ],
                "trading_enabled": False,
                "live_execution": "not_implemented",
            })

        if path == "/engine/capabilities" and method == "GET":
            return Response.json({
                "research": ["csv_data_contract", "moving_average_example",
                             "deterministic_backtesting", "risk_checks",
                             "return_risk_analytics", "walk_forward_splits"],
                "integrations": "catalog_only_not_connected",
                "broker_execution": "not_implemented",
                "persistent_risk_state": "not_implemented",
                "trading_enabled": False,
            })

        if path == "/engine/backtest":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                if not isinstance(payload, dict):
                    raise ValueError("request body must be a JSON object")
                result = run_backtest_payload(payload)
                return Response.json({"ok": True, "result": result})
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/telegram/webhook":
            # Keep Telegram fail-closed until a real update handler and durable
            # idempotency store have been implemented and tested.
            return Response.json({
                "ok": False,
                "error": "telegram_handler_not_implemented",
                "trading_enabled": False,
            }, status=503)

        return Response.json({"ok": False, "error": "not_found"}, status=404)
