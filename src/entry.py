from __future__ import annotations

import hmac
import json
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

try:
    from workers import Response, WorkerEntrypoint
except ModuleNotFoundError as error:
    # The Workers SDK requires the JavaScript runtime. Keep pure engine tests
    # runnable under CPython without changing the deployed Workers behavior.
    if error.name not in ("workers", "js"):
        raise

    class WorkerEntrypoint:
        pass

    class Response:
        @staticmethod
        def json(body, status=200):
            return {"body": body, "status": status}


from autotrader import analytics, backtest, contracts, data, exchange_data, integrations, market_data, mini_app, paper, risk, strategies, walk_forward  # noqa: F401
from autotrader.telegram_auth import validate_init_data
from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar, OrderIntent, Side
from autotrader.market_data import fetch_binance_klines
from autotrader.paper import process_paper_bar, validate_paper_config, warmup_paper_state
from autotrader.risk import RiskLimits, RiskManager, RiskSnapshot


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


def _field(value: object, name: str):
    try:
        return value[name]
    except (TypeError, KeyError, AttributeError):
        return getattr(value, name)


async def _first(db, sql: str, *params):
    return await db.prepare(sql).bind(*params).first()


async def _all(db, sql: str, *params):
    result = await db.prepare(sql).bind(*params).all()
    return list(_field(result, "results"))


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

    strategy = strategies.MovingAverageCross(
        symbol=symbol,
        fast_period=fast_period,
        slow_period=slow_period,
        quantity=_decimal(payload["quantity"], "quantity"),
    )
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=_decimal(payload["initial_cash"], "initial_cash"),
            fee_rate=_decimal(payload["fee_rate"], "fee_rate"),
            slippage_rate=_decimal(payload["slippage_rate"], "slippage_rate"),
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


async def _tick_paper_session(db, session_id: str) -> dict:
    row = await _first(
        db,
        "SELECT id, symbol, config_json, state_json, status FROM paper_sessions WHERE id = ?",
        session_id,
    )
    if row is None:
        raise KeyError("paper session not found")
    if _field(row, "status") != "running":
        return {"session_id": session_id, "status": _field(row, "status"), "processed_bars": 0}

    config = json.loads(_field(row, "config_json"))
    state = json.loads(_field(row, "state_json"))
    limit = min(max(int(config["slow_period"]) + 4, 10), 1000)
    bars = await fetch_binance_klines(
        config["symbol"], config["interval"], limit=limit, closed_only=True
    )

    processed = 0
    events: list[dict] = []
    for bar in bars:
        last_timestamp = state.get("last_bar_timestamp")
        if last_timestamp and bar.timestamp.isoformat() <= last_timestamp:
            continue
        state, bar_events = process_paper_bar(state, bar, config)
        processed += 1
        for event in bar_events:
            event = {**event, "timestamp": bar.timestamp.isoformat(), "symbol": bar.symbol}
            events.append(event)
            if event["type"] == "fill":
                await db.prepare(
                    "INSERT INTO paper_fills (session_id, timestamp, symbol, side, quantity, price, fee, reason) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                ).bind(
                    session_id, event["timestamp"], event["symbol"], event["side"],
                    event["quantity"], event["price"], event["fee"], event["reason"],
                ).run()

    if processed:
        now = datetime.now(timezone.utc).isoformat()
        await db.prepare(
            "UPDATE paper_sessions SET state_json = ?, updated_at = ? WHERE id = ?"
        ).bind(json.dumps(state), now, session_id).run()

    return {
        "session_id": session_id,
        "status": "running",
        "processed_bars": processed,
        "events": events,
        "state": state,
        "trading_enabled": False,
    }


def _authorize_mini_app(request, env) -> dict:
    token = getattr(env, "TELEGRAM_BOT_TOKEN", None)
    owner_id = getattr(env, "TELEGRAM_ALLOWED_USER_ID", None)
    authorization = request.headers.get("Authorization") or ""
    if not authorization.startswith("tma "):
        raise PermissionError("Open the Mini App from the private Telegram bot")
    return validate_init_data(
        authorization[4:], str(token or ""), str(owner_id or "")
    )


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        parsed = urlsplit(request.url)
        path = parsed.path
        method = request.method.upper()

        if path == "/app" and method == "GET":
            return Response(
                mini_app.MINI_APP_HTML,
                headers={
                    "content-type": "text/html;charset=UTF-8",
                    "cache-control": "no-store",
                    "x-content-type-options": "nosniff",
                    "referrer-policy": "no-referrer",
                    "content-security-policy": "default-src 'self'; script-src 'self' https://telegram.org 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'",
                },
            )

        if path == "/api/overview" and method == "GET":
            try:
                _authorize_mini_app(request, self.env)
                row = await _first(
                    self.env.DB,
                    "SELECT COUNT(*) AS count FROM paper_sessions WHERE status = 'running'",
                )
                return Response.json({
                    "ok": True,
                    "service": "online",
                    "running_sessions": int(_field(row, "count")),
                    "live_orders": "disabled",
                    "server_time": datetime.now(timezone.utc).isoformat(),
                }, headers={"cache-control": "no-store"})
            except PermissionError as error:
                return Response.json({"ok": False, "error": str(error)}, status=401)

        if path == "/api/sessions/control" and method == "POST":
            try:
                _authorize_mini_app(request, self.env)
                payload = await request.json()
                action = str(payload.get("action", ""))
                statuses = {
                    "pause": ("paused", ("running",)),
                    "resume": ("running", ("paused",)),
                    "stop": ("stopped", ("running", "paused")),
                }
                if action not in statuses:
                    return Response.json({"ok": False, "error": "action must be pause, resume or stop"}, status=400)
                next_status, previous_statuses = statuses[action]
                placeholders = ",".join("?" for _ in previous_statuses)
                result = await self.env.DB.prepare(
                    f"UPDATE paper_sessions SET status = ?, updated_at = ? WHERE status IN ({placeholders})"
                ).bind(next_status, datetime.now(timezone.utc).isoformat(), *previous_statuses).run()
                changed = int(_field(_field(result, "meta"), "changes"))
                return Response.json({
                    "ok": True, "action": action, "changed_sessions": changed,
                    "status": next_status, "execution": "paper_only",
                })
            except PermissionError as error:
                return Response.json({"ok": False, "error": str(error)}, status=401)
            except (ValueError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/api/market-data" and method == "GET":
            try:
                _authorize_mini_app(request, self.env)
                query = parse_qs(parsed.query)
                exchange = query.get("exchange", ["binance"])[0].lower()
                symbol = query.get("symbol", ["BTCUSDT"])[0]
                interval = query.get("interval", ["1m"])[0]
                limit = int(query.get("limit", ["100"])[0])
                market = await exchange_data.fetch_exchange_klines(
                    exchange, symbol, interval, limit
                )
                return Response.json({"ok": True, **market}, headers={"cache-control": "no-store"})
            except PermissionError as error:
                return Response.json({"ok": False, "error": str(error)}, status=401)
            except (ValueError, RuntimeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=502)

        if path == "/health" and method == "GET":
            return Response.json({
                "ok": True,
                "service": "autonomous-trading-bot",
                "runtime": "cloudflare-python-workers",
                "research_core_loaded": True,
                "persistent_state": "d1",
                "market_data": list(exchange_data.SUPPORTED_EXCHANGES),
                "paper_trading": "enabled_when_session_configured",
                "telegram": "owner_only_when_TELEGRAM_ALLOWED_USER_ID_is_configured",
                "mini_app": "/app",
                "paper_api_configured": bool(getattr(self.env, "BOT_API_TOKEN", None)),
                "trading_enabled": False,
                "live_execution": "not_implemented",
            })

        if path == "/engine/capabilities" and method == "GET":
            return Response.json({
                "research": [
                    "deterministic_backtesting", "risk_checks", "return_risk_analytics",
                    "walk_forward_splits", "live_public_ohlcv_from_7_exchanges",
                ],
                "paper_trading": ["persistent_sessions", "scheduled_market_ticks", "risk_gated_simulated_fills"],
                "telegram": ["owner_allowlist", "private_chat_only", "status_commands", "market_commands", "paper_session_controls", "mini_app", "update_deduplication"],
                "market_data_exchanges": list(exchange_data.SUPPORTED_EXCHANGES),
                "mini_app": "telegram_init_data_authenticated",
                "broker_execution": "not_implemented",
                "trading_enabled": False,
            })

        if path == "/engine/backtest":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                if not isinstance(payload, dict):
                    raise ValueError("request body must be a JSON object")
                return Response.json({"ok": True, "result": run_backtest_payload(payload)})
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/market-data/providers" and method == "GET":
            return Response.json({
                "providers": list(exchange_data.SUPPORTED_EXCHANGES),
                "data_mode": "live_public_exchange_apis",
                "authenticated_account_access": False,
            })

        if path == "/market-data/klines" and method == "GET":
            query = parse_qs(parsed.query)
            try:
                exchange = query.get("exchange", ["binance"])[0].lower()
                symbol = query.get("symbol", [""])[0].upper()
                interval = query.get("interval", ["1m"])[0]
                limit = int(query.get("limit", ["100"])[0])
                market = await exchange_data.fetch_exchange_klines(exchange, symbol, interval, limit)
                return Response.json({"ok": True, **market})
            except (ValueError, RuntimeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=502)

        if path == "/risk/evaluate" and method == "POST":
            try:
                payload = await request.json()
                limits = RiskLimits(
                    max_order_notional=_decimal(payload["limits"]["max_order_notional"], "max_order_notional"),
                    max_position_notional=_decimal(payload["limits"]["max_position_notional"], "max_position_notional"),
                    max_daily_loss_fraction=_decimal(payload["limits"]["max_daily_loss_fraction"], "max_daily_loss_fraction"),
                    max_drawdown_fraction=_decimal(payload["limits"]["max_drawdown_fraction"], "max_drawdown_fraction"),
                    max_open_positions=int(payload["limits"]["max_open_positions"]),
                )
                snapshot = RiskSnapshot(
                    equity=_decimal(payload["snapshot"]["equity"], "equity"),
                    day_start_equity=_decimal(payload["snapshot"]["day_start_equity"], "day_start_equity"),
                    peak_equity=_decimal(payload["snapshot"]["peak_equity"], "peak_equity"),
                    current_position_quantity=_decimal(payload["snapshot"]["current_position_quantity"], "current_position_quantity"),
                    mark_price=_decimal(payload["snapshot"]["mark_price"], "mark_price"),
                    open_positions_count=int(payload["snapshot"]["open_positions_count"]),
                    contract_multiplier=_decimal(payload["snapshot"]["contract_multiplier"], "contract_multiplier"),
                )
                intent = OrderIntent(
                    symbol=str(payload["intent"]["symbol"]),
                    side=Side(payload["intent"]["side"]),
                    quantity=_decimal(payload["intent"]["quantity"], "quantity"),
                    reason=str(payload["intent"]["reason"]),
                )
                decision = RiskManager(limits).evaluate(intent, snapshot)
                return Response.json({
                    "ok": True, "allowed": decision.allowed,
                    "state": decision.state.value, "reason": decision.reason,
                    "trading_enabled": False,
                })
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/paper/sessions" or path.startswith("/paper/sessions/"):
            api_token = getattr(self.env, "BOT_API_TOKEN", None)
            if not api_token:
                return Response.json({"ok": False, "error": "paper_api_token_not_configured"}, status=503)
            authorization = request.headers.get("Authorization") or ""
            if not hmac.compare_digest(str(authorization), f"Bearer {api_token}"):
                return Response.json({"ok": False, "error": "unauthorized"}, status=401)

        if path == "/paper/sessions" and method == "POST":
            try:
                config = validate_paper_config(await request.json())
                session_id = str(uuid4())
                now = datetime.now(timezone.utc).isoformat()
                warmup_bars = await fetch_binance_klines(
                    config["symbol"], config["interval"],
                    limit=config["slow_period"] + 1, closed_only=True,
                )
                state = warmup_paper_state(config, warmup_bars)
                await self.env.DB.prepare(
                    "INSERT INTO paper_sessions (id, symbol, config_json, state_json, status, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'running', ?, ?)"
                ).bind(
                    session_id, config["symbol"], json.dumps(config),
                    json.dumps(state), now, now,
                ).run()
                return Response.json({
                    "ok": True, "session_id": session_id, "status": "running",
                    "symbol": config["symbol"], "interval": config["interval"],
                    "warmed_up_through": state["last_bar_timestamp"],
                    "next_step": "The session will process only new closed candles on the minute schedule.",
                    "trading_enabled": False,
                }, status=201)
            except (ValueError, TypeError, KeyError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path.startswith("/paper/sessions/"):
            parts = path.strip("/").split("/")
            if len(parts) not in (3, 4):
                return Response.json({"ok": False, "error": "not_found"}, status=404)
            session_id = parts[2]
            if len(parts) == 4 and parts[3] == "tick" and method == "POST":
                try:
                    return Response.json({"ok": True, **(await _tick_paper_session(self.env.DB, session_id))})
                except KeyError as error:
                    return Response.json({"ok": False, "error": str(error)}, status=404)
                except (ValueError, RuntimeError) as error:
                    return Response.json({"ok": False, "error": str(error)}, status=502)
            if len(parts) == 4 and parts[3] in ("pause", "resume", "stop") and method == "POST":
                status = {"pause": "paused", "resume": "running", "stop": "stopped"}[parts[3]]
                await self.env.DB.prepare(
                    "UPDATE paper_sessions SET status = ?, updated_at = ? WHERE id = ?"
                ).bind(status, datetime.now(timezone.utc).isoformat(), session_id).run()
                row = await _first(self.env.DB, "SELECT id FROM paper_sessions WHERE id = ?", session_id)
                if row is None:
                    return Response.json({"ok": False, "error": "paper session not found"}, status=404)
                return Response.json({"ok": True, "session_id": session_id, "status": status, "trading_enabled": False})
            if len(parts) == 3 and method == "GET":
                row = await _first(
                    self.env.DB,
                    "SELECT id, symbol, state_json, status, created_at, updated_at FROM paper_sessions WHERE id = ?",
                    session_id,
                )
                if row is None:
                    return Response.json({"ok": False, "error": "paper session not found"}, status=404)
                state = json.loads(_field(row, "state_json"))
                return Response.json({
                    "ok": True, "session_id": session_id, "symbol": _field(row, "symbol"),
                    "status": _field(row, "status"), "state": state,
                    "created_at": _field(row, "created_at"), "updated_at": _field(row, "updated_at"),
                    "trading_enabled": False,
                })

        if path == "/telegram/webhook":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            secret = getattr(self.env, "TELEGRAM_WEBHOOK_SECRET", None)
            token = getattr(self.env, "TELEGRAM_BOT_TOKEN", None)
            if not secret or not token:
                return Response.json({"ok": False, "error": "telegram_secrets_not_configured"}, status=503)
            supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token") or ""
            if not hmac.compare_digest(str(supplied), str(secret)):
                return Response.json({"ok": False, "error": "unauthorized"}, status=401)
            try:
                update = await request.json()
                update_id = str(int(update["update_id"]))
            except (ValueError, TypeError, KeyError):
                return Response.json({"ok": False, "error": "invalid_telegram_update"}, status=400)
            allowed_user_id = getattr(self.env, "TELEGRAM_ALLOWED_USER_ID", None)
            if not allowed_user_id:
                return Response.json({"ok": False, "error": "telegram_owner_id_not_configured"}, status=503)
            message = update.get("message") or update.get("edited_message") or {}
            sender = message.get("from") or {}
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            sender_id = str(sender.get("id", ""))
            if chat.get("type") != "private" or not hmac.compare_digest(sender_id, str(allowed_user_id)):
                return Response.json({"ok": True, "ignored": True})
            claim = await self.env.DB.prepare(
                "INSERT OR IGNORE INTO telegram_updates (update_id, processed_at) VALUES (?, ?)"
            ).bind(update_id, datetime.now(timezone.utc).isoformat()).run()
            if int(_field(_field(claim, "meta"), "changes")) == 0:
                return Response.json({"ok": True, "duplicate": True})
            command = str(message.get("text") or "").strip().split(" ", 1)[0].lower().split("@", 1)[0]
            reply = None
            reply_markup = None
            if command == "/start":
                reply = (
                    "Autonomous Trading Bot is online.\n"
                    "This bot is private to its configured Telegram owner.\n"
                    "Market data comes from live public exchange APIs.\n"
                    "Real order execution is not enabled."
                )
                reply_markup = {"inline_keyboard": [[{
                    "text": "Open market monitor",
                    "web_app": {"url": "https://autonomous-trading-bot.fernjs44.workers.dev/app"},
                }]]}
            elif command in ("/help", "/commands"):
                reply = (
                    "Commands:\n"
                    "/start — open the private monitor\n"
                    "/app — open the mini app\n"
                    "/status — service and session status\n"
                    "/markets — connected public market-data exchanges\n"
                    "/pause — pause all paper sessions\n"
                    "/resume — resume paused paper sessions\n"
                    "/stop — stop all paper sessions\n"
                    "/help — command list"
                )
            elif command == "/app":
                reply = "Open the private market monitor."
                reply_markup = {"inline_keyboard": [[{
                    "text": "Open market monitor",
                    "web_app": {"url": "https://autonomous-trading-bot.fernjs44.workers.dev/app"},
                }]]}
            elif command == "/status":
                count_row = await _first(
                    self.env.DB,
                    "SELECT COUNT(*) AS count FROM paper_sessions WHERE status = 'running'",
                )
                reply = (
                    "Service: online\n"
                    f"Running paper sessions: {_field(count_row, 'count')}\n"
                    "Market data: 7 public exchange APIs\n"
                    "Live orders: disabled"
                )
            elif command == "/markets":
                reply = "Live public market data: " + ", ".join(exchange_data.SUPPORTED_EXCHANGES)
            elif command == "/pause":
                await self.env.DB.prepare(
                    "UPDATE paper_sessions SET status = 'paused', updated_at = ? WHERE status = 'running'"
                ).bind(datetime.now(timezone.utc).isoformat()).run()
                reply = "All running paper sessions paused."
            elif command == "/resume":
                await self.env.DB.prepare(
                    "UPDATE paper_sessions SET status = 'running', updated_at = ? WHERE status = 'paused'"
                ).bind(datetime.now(timezone.utc).isoformat()).run()
                reply = "All paused paper sessions resumed."
            elif command == "/stop":
                await self.env.DB.prepare(
                    "UPDATE paper_sessions SET status = 'stopped', updated_at = ? WHERE status IN ('running','paused')"
                ).bind(datetime.now(timezone.utc).isoformat()).run()
                reply = "All paper sessions stopped. They will not restart automatically."
            else:
                reply = "Unknown command. Send /help to see available commands."
            from pyodide.http import pyfetch
            try:
                telegram_response = await pyfetch(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    method="POST",
                    headers={"Content-Type": "application/json"},
                    body=json.dumps({
                        "chat_id": chat_id,
                        "text": reply,
                        **({"reply_markup": reply_markup} if reply_markup else {}),
                    }),
                )
                if not telegram_response.ok:
                    raise RuntimeError("Telegram API returned a non-success status")
                if command == "/start":
                    await pyfetch(
                        f"https://api.telegram.org/bot{token}/setMyCommands",
                        method="POST",
                        headers={"Content-Type": "application/json"},
                        body=json.dumps({"commands": [
                            {"command": "start", "description": "Open private market monitor"},
                            {"command": "app", "description": "Open mini app"},
                            {"command": "status", "description": "Service status"},
                            {"command": "markets", "description": "Connected exchanges"},
                            {"command": "pause", "description": "Pause paper sessions"},
                            {"command": "resume", "description": "Resume paper sessions"},
                            {"command": "stop", "description": "Stop paper sessions"},
                            {"command": "help", "description": "Show commands"},
                        ]}),
                    )
                    await pyfetch(
                        f"https://api.telegram.org/bot{token}/setChatMenuButton",
                        method="POST",
                        headers={"Content-Type": "application/json"},
                        body=json.dumps({
                            "chat_id": chat_id,
                            "menu_button": {
                                "type": "web_app",
                                "text": "Open monitor",
                                "web_app": {"url": "https://autonomous-trading-bot.fernjs44.workers.dev/app"},
                            },
                        }),
                    )
            except Exception:
                await self.env.DB.prepare(
                    "DELETE FROM telegram_updates WHERE update_id = ?"
                ).bind(update_id).run()
                return Response.json({"ok": False, "error": "telegram_api_unavailable"}, status=503)
            return Response.json({"ok": True})

        return Response.json({"ok": False, "error": "not_found"}, status=404)

    async def scheduled(self, controller, env, ctx):
        rows = await _all(
            env.DB,
            "SELECT id FROM paper_sessions WHERE status = 'running' ORDER BY created_at LIMIT 25",
        )
        for row in rows:
            await _tick_paper_session(env.DB, str(_field(row, "id")))
