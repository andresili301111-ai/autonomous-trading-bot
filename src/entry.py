from __future__ import annotations

import hmac
import json
import re
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlsplit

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


from autotrader import analytics, backtest, contracts, data, derivative_data, derivatives, exchange_data, integrations, mini_app, okx_private, portfolio_controls, portfolio_risk, risk, strategies, volatility, walk_forward  # noqa: F401
from autotrader.telegram_auth import is_owner_private_message, validate_init_data
from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar, OrderIntent, Side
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


def _env_binding(env, name: str):
    try:
        return env[name]
    except (TypeError, KeyError, AttributeError):
        return getattr(env, name, None)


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


def _authorize_mini_app(request, env) -> dict:
    token = getattr(env, "TELEGRAM_BOT_TOKEN", None)
    owner_id = getattr(env, "TELEGRAM_ALLOWED_USER_ID", None)
    authorization = request.headers.get("Authorization") or ""
    if not authorization.startswith("tma "):
        raise PermissionError("Open the Mini App from the private Telegram bot")
    return validate_init_data(
        authorization[4:], str(token or ""), str(owner_id or "")
    )


TELEGRAM_WEBHOOK_URL = "https://autonomous-trading-bot.fernjs44.workers.dev/telegram/webhook"


def _telegram_webhook_payload(secret: str) -> dict:
    if not isinstance(secret, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
        raise ValueError("TELEGRAM_WEBHOOK_SECRET must be 1-256 ASCII letters, digits, underscores or hyphens")
    return {
        "url": TELEGRAM_WEBHOOK_URL,
        "secret_token": secret,
        "allowed_updates": ["message", "edited_message"],
        "drop_pending_updates": False,
    }


class Default(WorkerEntrypoint):
    async def scheduled(self, controller, env, ctx):
        runtime_env = self.env
        token = _env_binding(runtime_env, "TELEGRAM_BOT_TOKEN") or _env_binding(env, "TELEGRAM_BOT_TOKEN")
        secret = _env_binding(runtime_env, "TELEGRAM_WEBHOOK_SECRET") or _env_binding(env, "TELEGRAM_WEBHOOK_SECRET")
        if not token or not secret:
            print("Telegram cron binding diagnostics", {
                "entrypoint_env_type": type(runtime_env).__name__,
                "scheduled_env_type": type(env).__name__,
                "entrypoint_token_present": bool(_env_binding(runtime_env, "TELEGRAM_BOT_TOKEN")),
                "entrypoint_secret_present": bool(_env_binding(runtime_env, "TELEGRAM_WEBHOOK_SECRET")),
                "scheduled_token_present": bool(_env_binding(env, "TELEGRAM_BOT_TOKEN")),
                "scheduled_secret_present": bool(_env_binding(env, "TELEGRAM_WEBHOOK_SECRET")),
            })
            raise RuntimeError("Telegram webhook secrets are not accessible in the scheduled Worker environment")

        payload = _telegram_webhook_payload(str(secret))
        from pyodide.http import pyfetch

        response = await pyfetch(
            f"https://api.telegram.org/bot{token}/setWebhook",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps(payload),
        )
        if not response.ok:
            raise RuntimeError("Telegram setWebhook request failed")
        result = await response.json()
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise RuntimeError("Telegram rejected webhook registration; check bot token and webhook secret")

        verification = await pyfetch(
            f"https://api.telegram.org/bot{token}/getWebhookInfo",
            method="GET",
        )
        if not verification.ok:
            raise RuntimeError("Telegram getWebhookInfo verification request failed")
        verification_result = await verification.json()
        webhook_info = verification_result.get("result") if isinstance(verification_result, dict) else None
        if (
            not isinstance(verification_result, dict)
            or verification_result.get("ok") is not True
            or not isinstance(webhook_info, dict)
            or webhook_info.get("url") != TELEGRAM_WEBHOOK_URL
        ):
            raise RuntimeError("Telegram webhook URL verification failed")
        print(f"Telegram webhook verified by cron: {controller.cron}")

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
                return Response.json({
                    "ok": True,
                    "service": "online",
                    "market_data_exchanges": list(exchange_data.SUPPORTED_EXCHANGES),
                "derivative_data_exchanges": ["okx"],
                    "exchange_accounts": (
                        "okx_credentials_configured"
                        if all(getattr(self.env, key, None) for key in (
                            "OKX_API_KEY", "OKX_API_SECRET", "OKX_API_PASSPHRASE"
                        ))
                        else "not_configured"
                    ),
                    "live_orders": "disabled",
                    "server_time": datetime.now(timezone.utc).isoformat(),
                })
            except PermissionError as error:
                return Response.json({"ok": False, "error": str(error)}, status=401)

        if path == "/api/account/okx" and method == "GET":
            try:
                _authorize_mini_app(request, self.env)
                snapshot = await okx_private.fetch_okx_account_snapshot(self.env)
                return Response.json({"ok": True, **snapshot})
            except PermissionError as error:
                return Response.json({"ok": False, "error": str(error)}, status=401)
            except RuntimeError as error:
                message = str(error)
                status = 503 if message == "okx_api_credentials_not_configured" else 502
                return Response.json({"ok": False, "error": message}, status=status)

        if path == "/api/market-data" and method == "GET":
            try:
                _authorize_mini_app(request, self.env)
                query = parse_qs(parsed.query)
                exchange = query.get("exchange", ["mexc"])[0].lower()
                symbol = query.get("symbol", ["BTCUSDT"])[0]
                interval = query.get("interval", ["1m"])[0]
                limit = int(query.get("limit", ["100"])[0])
                market = await exchange_data.fetch_exchange_klines(
                    exchange, symbol, interval, limit
                )
                return Response.json({"ok": True, **market})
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
                "derivative_market_data": ["okx_public_futures", "okx_public_perpetuals", "okx_public_options"],
                "market_data": list(exchange_data.SUPPORTED_EXCHANGES),
                "telegram": "owner_only_when_TELEGRAM_ALLOWED_USER_ID_is_configured",
                "mini_app": "/app",
                "trading_enabled": False,
                "live_execution": "not_implemented",
            })

        if path == "/engine/capabilities" and method == "GET":
            return Response.json({
                "research": [
                    "deterministic_backtesting", "risk_checks", "return_risk_analytics",
                    "walk_forward_splits", "live_public_ohlcv_from_10_exchanges", "black76_option_price_and_greeks", "black_scholes_merton", "american_option_crr", "bsm_implied_volatility",
                    "option_portfolio_greek_stress", "exchange_fitted_option_iv_surface",
                    "implied_volatility_bisection", "linear_futures_pnl_and_funding",
                    "portfolio_covariance", "historical_var_cvar", "expected_shortfall",
                    "multi_asset_pretrade_risk", "reduce_only_and_halt_modes",
                    "realized_volatility", "ewma_volatility", "garch11_volatility",
                ],
                "telegram": ["owner_allowlist", "private_chat_only", "status_commands", "market_commands", "derivatives_command", "read_only_account_command", "mini_app", "update_deduplication"],
                "market_data_exchanges": list(exchange_data.SUPPORTED_EXCHANGES),
                "mini_app": "telegram_init_data_authenticated",
                "derivative_market_data": ["okx_futures", "okx_perpetuals", "okx_options"],
                "account_access": ["okx_authenticated_read_only_account_snapshot"],
                "broker_execution": "not_implemented",
                "trading_enabled": False,
            })

        if path == "/derivatives/markets" and method == "GET":
            query = parse_qs(parsed.query)
            try:
                exchange = query.get("exchange", ["okx"])[0].lower()
                if exchange != "okx":
                    raise ValueError("derivative market discovery currently supports verified OKX EEA public data only")
                kind = query.get("kind", ["option"])[0]
                family = query.get("family", ["BTC-USD"])[0]
                limit = int(query.get("limit", ["100"])[0])
                markets = await derivative_data.fetch_okx_markets(kind, family, limit)
                return Response.json({"ok": True, **markets})
            except ValueError as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)
            except RuntimeError as error:
                return Response.json({"ok": False, "error": str(error)}, status=502)

        if path == "/derivatives/catalogue" and method == "GET":
            query = parse_qs(parsed.query)
            try:
                limit = int(query.get("limit", ["2000"])[0])
                catalogue = await derivative_data.fetch_okx_derivatives_catalogue(limit=limit)
                return Response.json({"ok": True, **catalogue})
            except ValueError as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)
            except RuntimeError as error:
                return Response.json({"ok": False, "error": str(error)}, status=502)

        if path == "/derivatives/options/surface" and method == "GET":
            query = parse_qs(parsed.query)
            try:
                underlying = query.get("uly", ["BTC-USD"])[0]
                limit = int(query.get("limit", ["200"])[0])
                surface = await derivative_data.fetch_okx_option_surface(
                    underlying, limit=limit
                )
                return Response.json({"ok": True, **surface})
            except ValueError as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)
            except RuntimeError as error:
                return Response.json({"ok": False, "error": str(error)}, status=502)

        if path == "/derivatives/snapshot" and method == "GET":
            query = parse_qs(parsed.query)
            try:
                exchange = query.get("exchange", ["okx"])[0].lower()
                if exchange != "okx":
                    raise ValueError("live derivatives snapshots currently support verified OKX EEA data only")
                kind = query.get("kind", ["perpetual"])[0]
                inst_id = query.get("instId", [""])[0]
                depth = int(query.get("depth", ["5"])[0])
                snapshot = await derivative_data.fetch_okx_market_snapshot(
                    inst_id, kind, depth=depth
                )
                return Response.json({"ok": True, **snapshot})
            except ValueError as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)
            except RuntimeError as error:
                return Response.json({"ok": False, "error": str(error)}, status=502)

        if path == "/quant/option/black76":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                result = derivatives.black76(
                    forward=float(payload["forward"]),
                    strike=float(payload["strike"]),
                    time_to_expiry_years=float(payload["time_to_expiry_years"]),
                    volatility=float(payload["volatility"]),
                    risk_free_rate=float(payload["risk_free_rate"]),
                    right=payload["right"],
                )
                return Response.json({"ok": True, "model": "black76", "result": asdict(result)})
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/option/black-scholes":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                result = derivatives.black_scholes_merton(
                    spot=float(payload["spot"]),
                    strike=float(payload["strike"]),
                    time_to_expiry_years=float(payload["time_to_expiry_years"]),
                    volatility=float(payload["volatility"]),
                    risk_free_rate=float(payload["risk_free_rate"]),
                    dividend_yield=float(payload["dividend_yield"]),
                    right=payload["right"],
                )
                return Response.json({"ok": True, "model": "black_scholes_merton", "result": asdict(result)})
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/option/american-binomial":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                result = derivatives.american_option_crr(
                    spot=float(payload["spot"]),
                    strike=float(payload["strike"]),
                    time_to_expiry_years=float(payload["time_to_expiry_years"]),
                    volatility=float(payload["volatility"]),
                    risk_free_rate=float(payload["risk_free_rate"]),
                    dividend_yield=float(payload["dividend_yield"]),
                    right=payload["right"],
                    steps=int(payload.get("steps", 200)),
                )
                return Response.json({
                    "ok": True, "model": "american_crr_binomial",
                    "result": asdict(result), "trading_enabled": False,
                })
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/option/implied-volatility-bsm":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                volatility_value = derivatives.implied_volatility_black_scholes_merton(
                    market_price=float(payload["market_price"]),
                    spot=float(payload["spot"]),
                    strike=float(payload["strike"]),
                    time_to_expiry_years=float(payload["time_to_expiry_years"]),
                    risk_free_rate=float(payload["risk_free_rate"]),
                    dividend_yield=float(payload["dividend_yield"]),
                    right=payload["right"],
                )
                return Response.json({
                    "ok": True, "model": "bsm_bisection",
                    "implied_volatility": volatility_value, "trading_enabled": False,
                })
            except (ValueError, KeyError, TypeError, ArithmeticError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/option/portfolio-stress":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                exposure = derivatives.aggregate_option_greeks(payload["positions"])
                stress = derivatives.second_order_option_stress_pnl(
                    exposure,
                    float(payload["underlying_change"]),
                    float(payload["volatility_change"]),
                    float(payload["elapsed_days"]),
                    float(payload.get("rate_change", 0.0)),
                )
                return Response.json({
                    "ok": True,
                    "aggregated_greeks": asdict(exposure),
                    "approximate_stress_pnl": stress,
                    "method": "second_order_greek_approximation",
                    "trading_enabled": False,
                })
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/option/implied-volatility":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                volatility = derivatives.implied_volatility_black76(
                    market_price=float(payload["market_price"]),
                    forward=float(payload["forward"]),
                    strike=float(payload["strike"]),
                    time_to_expiry_years=float(payload["time_to_expiry_years"]),
                    risk_free_rate=float(payload["risk_free_rate"]),
                    right=payload["right"],
                )
                return Response.json({"ok": True, "model": "black76_bisection", "implied_volatility": volatility})
            except (ValueError, KeyError, TypeError, ArithmeticError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/futures/pnl":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                position = derivatives.LinearFuture(
                    multiplier=float(payload["multiplier"]),
                    quantity=float(payload["quantity"]),
                    side=payload["side"],
                )
                pnl = position.pnl(float(payload["entry_price"]), float(payload["exit_price"]))
                funding = position.funding_cashflow(
                    float(payload["mark_price"]), float(payload["funding_rate"])
                )
                return Response.json({
                    "ok": True,
                    "model": "linear_future",
                    "realized_price_pnl": pnl,
                    "funding_cashflow": funding,
                    "combined_pnl_before_fees": pnl + funding,
                    "trading_enabled": False,
                })
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/volatility":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                returns = payload["returns"]
                model = str(payload["model"]).lower()
                if model == "realized":
                    value = volatility.realized_volatility(
                        returns, int(payload["periods_per_year"])
                    )
                    return Response.json({"ok": True, "model": model, "annualized_volatility": value})
                if model == "ewma":
                    value = volatility.ewma_variance_forecast(
                        returns, float(payload["decay"])
                    )
                    return Response.json({"ok": True, "model": model, "conditional_variance": value})
                if model == "garch11":
                    value = volatility.garch11_variance_forecast(
                        returns, float(payload["omega"]), float(payload["alpha"]),
                        float(payload["beta"]),
                    )
                    return Response.json({"ok": True, "model": model, "conditional_variance": value})
                raise ValueError("model must be realized, ewma or garch11")
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

        if path == "/quant/portfolio/risk":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                asset_returns = payload["asset_returns"]
                weights = [float(value) for value in payload["weights"]]
                periods_per_year = int(payload["periods_per_year"])
                covariance = portfolio_risk.covariance_matrix(asset_returns)
                if len(weights) != len(covariance):
                    raise ValueError("weights count must match asset return series")
                aligned_returns = list(zip(*asset_returns))
                portfolio_returns = [
                    sum(weight * value for weight, value in zip(weights, row))
                    for row in aligned_returns
                ]
                risk_result = portfolio_risk.historical_var_cvar(
                    portfolio_returns, float(payload.get("confidence", 0.99))
                )
                return Response.json({
                    "ok": True,
                    "observations": len(portfolio_returns),
                    "covariance": covariance,
                    "correlation": portfolio_risk.correlation_matrix(covariance),
                    "portfolio_variance": portfolio_risk.portfolio_variance(weights, covariance),
                    "annualized_volatility": portfolio_risk.annualized_portfolio_volatility(
                        weights, covariance, periods_per_year
                    ),
                    "historical_risk": risk_result,
                    "return_units": "decimal",
                    "trading_enabled": False,
                })
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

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

        if path == "/risk/pretrade":
            if method != "POST":
                return Response.json({"ok": False, "error": "method_not_allowed"}, status=405)
            try:
                payload = await request.json()
                policy_data = payload["policy"]
                state_data = payload["state"]
                proposal_data = payload["proposal"]
                policy = portfolio_controls.PortfolioRiskPolicy(
                    max_order_notional=Decimal(str(policy_data["max_order_notional"])),
                    max_gross_exposure=Decimal(str(policy_data["max_gross_exposure"])),
                    max_leverage=Decimal(str(policy_data["max_leverage"])),
                    max_margin_utilization=Decimal(str(policy_data["max_margin_utilization"])),
                    max_daily_loss_fraction=Decimal(str(policy_data["max_daily_loss_fraction"])),
                    max_drawdown_fraction=Decimal(str(policy_data["max_drawdown_fraction"])),
                    max_abs_delta_notional=Decimal(str(policy_data["max_abs_delta_notional"])),
                    max_abs_option_vega=Decimal(str(policy_data["max_abs_option_vega"])),
                    max_abs_option_gamma=Decimal(str(policy_data["max_abs_option_gamma"])),
                    max_open_positions=int(policy_data["max_open_positions"]),
                    allow_margin=policy_data["allow_margin"],
                    allow_futures=policy_data["allow_futures"],
                    allow_perpetuals=policy_data["allow_perpetuals"],
                    allow_options=policy_data["allow_options"],
                )
                state = portfolio_controls.PortfolioState(**{
                    key: Decimal(str(value)) if key != "open_positions_count" else int(value)
                    for key, value in state_data.items()
                })
                proposal = portfolio_controls.OrderProposal(**{
                    key: Decimal(str(value)) if key in {
                        "quantity", "order_notional", "initial_margin_change",
                        "gross_exposure_change", "delta_notional_change",
                        "option_vega_change", "option_gamma_change",
                        "current_instrument_quantity",
                    } else value
                    for key, value in proposal_data.items()
                })
                decision = portfolio_controls.PortfolioRiskEngine(policy).evaluate(proposal, state)
                return Response.json({
                    "ok": True,
                    "allowed": decision.allowed,
                    "mode": decision.mode.value,
                    "reasons": list(decision.reasons),
                    "projected": {
                        "gross_exposure": str(decision.projected_gross_exposure),
                        "margin_utilization": str(decision.projected_margin_utilization),
                        "delta_notional": str(decision.projected_delta_notional),
                        "option_vega": str(decision.projected_option_vega),
                        "option_gamma": str(decision.projected_option_gamma),
                    },
                    "trading_enabled": False,
                })
            except (ValueError, KeyError, TypeError) as error:
                return Response.json({"ok": False, "error": str(error)}, status=400)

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
            return Response.json({
                "ok": False,
                "error": "paper_trading_disabled; simulated executions are not part of this bot",
            }, status=410)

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
            if not is_owner_private_message(message, str(allowed_user_id)):
                return Response.json({"ok": True, "ignored": True})
            chat_id = message["chat"]["id"]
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
                    "/status — service status\n"
                    "/markets — live public spot feeds\n"
                    "/derivatives — live futures, perpetuals and options\n"
                    "/account — read-only OKX account snapshot\n"
                    "/help — command list"
                )
            elif command == "/app":
                reply = "Open the private market monitor."
                reply_markup = {"inline_keyboard": [[{
                    "text": "Open market monitor",
                    "web_app": {"url": "https://autonomous-trading-bot.fernjs44.workers.dev/app"},
                }]]}
            elif command == "/status":
                reply = (
                    "Service: online\n"
                    f"Public market-data feeds: {len(exchange_data.SUPPORTED_EXCHANGES)}\n"
                    "OKX API credentials: "
                    + ("configured" if all(getattr(self.env, key, None) for key in (
                        "OKX_API_KEY", "OKX_API_SECRET", "OKX_API_PASSPHRASE"
                    )) else "not configured")
                    + "\nLive order execution: not implemented"
                )
            elif command == "/markets":
                reply = "Live public spot market data: " + ", ".join(exchange_data.SUPPORTED_EXCHANGES)
            elif command == "/derivatives":
                try:
                    catalogue = await derivative_data.fetch_okx_derivatives_catalogue(limit=2000)
                    derivative_counts = [
                        f"{product['kind']}: {product['live_count']} live instruments "
                        f"across {product['families_count']} available families"
                        + (
                            f" ({len(product['unavailable_families'])} unsupported families skipped)"
                            if product["unavailable_families"] else ""
                        )
                        for product in catalogue["products"]
                    ]
                    reply = "OKX EEA public derivatives catalogue (all discovered families)\n" + "\n".join(derivative_counts)
                except (RuntimeError, ValueError):
                    reply = "OKX derivatives data is temporarily unavailable. No substitute data was used."
            elif command == "/account":
                try:
                    account = await okx_private.fetch_okx_account_snapshot(self.env)
                    balance_rows = account.get("balances") or []
                    equity = (
                        balance_rows[0].get("totalEq")
                        if balance_rows and isinstance(balance_rows[0], dict)
                        else None
                    )
                    equity_text = str(equity) if equity not in (None, "") else "not supplied by exchange"
                    reply = (
                        "OKX account (live, read-only)\n"
                        f"Total equity: {equity_text}\n"
                        f"Open positions: {len(account.get('positions', []))}\n"
                        f"Pending orders: {len(account.get('pending_orders', []))}\n"
                        "Order execution: disabled"
                    )
                except RuntimeError as error:
                    if str(error) == "okx_api_credentials_not_configured":
                        reply = "OKX account is not connected. Configure a read-only API key, secret and passphrase in Cloudflare Worker secrets."
                    else:
                        reply = "OKX account data is unavailable. Check the read-only API key permissions and exchange connectivity."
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
                        body=json.dumps({
                            "scope": {"type": "chat", "chat_id": chat_id},
                            "commands": [
                                {"command": "start", "description": "Open private market monitor"},
                                {"command": "app", "description": "Open mini app"},
                                {"command": "status", "description": "Service status"},
                                {"command": "markets", "description": "Live spot market feeds"},
                                {"command": "derivatives", "description": "Live futures and options catalogue"},
                                {"command": "account", "description": "Read-only exchange account"},
                                {"command": "help", "description": "Show commands"},
                            ],
                        }),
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

