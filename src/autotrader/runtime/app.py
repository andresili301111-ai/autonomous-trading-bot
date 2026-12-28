"""Authenticated FastAPI runtime for autonomous Bybit Demo Spot trading."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from decimal import Decimal
import os
import secrets
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from autotrader.exchanges import BybitSpotDemoAdapter, DemoCredentials
from autotrader.execution.ccxt_demo import CCXTDemoExecutionAdapter
from autotrader.execution.coordinator import ExecutionCoordinator
from autotrader.execution.lifecycle import DemoOrderLifecycle
from autotrader.persistence.models import EngineRuntimeState
from autotrader.persistence.store import SqlAlchemyEventStore
from autotrader.runtime.market_universe import load_market_universe_snapshot
from autotrader.runtime.recovery import recovery_is_safe
from autotrader.runtime.settings import RuntimeSettings
from autotrader.runtime.trading import run_demo_trading_cycle, verify_spot_recovery
from autotrader.storage.b2 import B2ObjectStore


logger = logging.getLogger(__name__)


class RuntimeRepository:
    def __init__(self, engine) -> None:
        self._engine = engine
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    def save(
        self,
        *,
        state: str,
        recovery_complete: bool,
        report: dict[str, Any] | None = None,
        error_code: str | None = None,
        startup: bool = False,
        trading_enabled: bool = False,
    ) -> None:
        now = datetime.now(timezone.utc)
        with self._sessions.begin() as session:
            row = session.get(EngineRuntimeState, "primary")
            if row is None:
                session.add(EngineRuntimeState(
                    id="primary",
                    mode="demo",
                    state=state,
                    trading_enabled=trading_enabled,
                    recovery_complete=recovery_complete,
                    report=report or {},
                    last_error_code=error_code,
                    last_startup_at=now,
                    last_reconciled_at=now if report is not None else None,
                    updated_at=now,
                ))
            else:
                row.mode = "demo"
                row.state = state
                row.trading_enabled = trading_enabled
                row.recovery_complete = recovery_complete
                merged_report = dict(row.report or {})
                if report is not None:
                    merged_report.update(report)
                row.report = merged_report
                row.last_error_code = error_code
                if startup:
                    row.last_startup_at = now
                if report is not None:
                    row.last_reconciled_at = now
                row.updated_at = now

    def save_metadata(self, key: str, value: Any) -> None:
        """Persist small non-secret runtime metadata without replacing recovery facts."""
        with self._sessions.begin() as session:
            row = session.get(EngineRuntimeState, "primary")
            if row is None:
                return
            report = dict(row.report or {})
            report[key] = value
            row.report = report
            row.updated_at = datetime.now(timezone.utc)

    def read(self) -> dict[str, Any] | None:
        with Session(self._engine) as session:
            row = session.get(EngineRuntimeState, "primary")
            if row is None:
                return None
            return {
                "mode": row.mode,
                "state": row.state,
                "trading_enabled": row.trading_enabled,
                "recovery_complete": row.recovery_complete,
                "report": row.report or {},
                "last_error_code": row.last_error_code,
                "last_startup_at": row.last_startup_at.isoformat() if row.last_startup_at else None,
                "last_reconciled_at": row.last_reconciled_at.isoformat() if row.last_reconciled_at else None,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }

    def read_metadata(self, key: str, default: Any = None) -> Any:
        snapshot = self.read()
        if not snapshot:
            return default
        return (snapshot.get("report") or {}).get(key, default)


async def _create_bybit_demo_runtime(settings: RuntimeSettings, event_store: SqlAlchemyEventStore):
    if not settings.bybit_demo_api_key or not settings.bybit_demo_api_secret:
        raise RuntimeError("Bybit Demo credentials are not configured")
    try:
        import ccxt.async_support as ccxt
    except ImportError as error:
        raise RuntimeError("CCXT async support is required; install the server extra") from error

    exchange = ccxt.bybit({
        "apiKey": settings.bybit_demo_api_key,
        "secret": settings.bybit_demo_api_secret,
        "enableRateLimit": True,
        "options": {"defaultType": "spot"},
    })
    try:
        credentials = DemoCredentials(
            api_key=settings.bybit_demo_api_key,
            secret=settings.bybit_demo_api_secret,
        )
        # The adapter's constructor applies CCXT's Demo switch before any API request.
        market_adapter = BybitSpotDemoAdapter(credentials=credentials, exchange=exchange)
        execution_adapter = CCXTDemoExecutionAdapter(market_adapter)
        lifecycle = DemoOrderLifecycle(
            ExecutionCoordinator(execution_adapter),
            event_store,
            venue="bybit",
            account_id="bybit-demo",
        )
        return exchange, market_adapter, execution_adapter, lifecycle
    except Exception:
        await exchange.close()
        raise


def _refresh_market_universe(app: FastAPI) -> dict[str, Any]:
    """Fetch and validate the cloud-produced market universe; never scan exchanges locally."""
    store: B2ObjectStore | None = app.state.object_store
    if store is None:
        raise RuntimeError("Backblaze B2 credentials are not configured")
    max_age = int(os.environ.get("MARKET_UNIVERSE_MAX_AGE_SECONDS", "3600"))
    document = load_market_universe_snapshot(store, max_age_seconds=max_age)
    app.state.market_universe_snapshot = document
    summary = {
        "created_at": document["created_at"],
        "total_candidates": document["total_candidates"],
        "complete_exchange_groups": sum(
            1 for group in document["groups"].values()
            if isinstance(group, dict) and group.get("status") == "complete"
        ),
        "bybit_spot_candidates": len(
            (document["groups"].get("bybit:spot") or {}).get("candidates", [])
        ),
    }
    app.state.market_universe_summary = summary
    return summary


async def _perform_recovery(app: FastAPI, *, startup: bool = False) -> None:
    settings: RuntimeSettings = app.state.settings
    repository: RuntimeRepository = app.state.repository
    if not settings.bybit_demo_api_key or not settings.bybit_demo_api_secret:
        repository.save(
            state="WAITING_FOR_DEMO_CREDENTIALS",
            recovery_complete=False,
            startup=startup,
            trading_enabled=False,
        )
        app.state.engine_state = "WAITING_FOR_DEMO_CREDENTIALS"
        return

    app.state.engine_state = "RECOVERING"
    repository.save(
        state="RECOVERING",
        recovery_complete=False,
        startup=startup,
        trading_enabled=False,
    )
    try:
        if app.state.market_adapter is None:
            (
                app.state.exchange,
                app.state.market_adapter,
                app.state.execution_adapter,
                app.state.lifecycle,
            ) = await _create_bybit_demo_runtime(settings, app.state.event_store)

        exchange = app.state.exchange
        lifecycle = app.state.lifecycle
        store: SqlAlchemyEventStore = app.state.event_store
        markets = await exchange.load_markets()

        # Persist current venue state, then refresh every durable order (including
        # terminal entries and TP/SL children) through its order-scoped fill history.
        await lifecycle.reconcile()
        local_orders = store.list_orders(venue="bybit", limit=10_000)
        unresolved = 1 if len(local_orders) >= 10_000 else 0
        checked = 0
        venue_orders = [order for order in local_orders if order.venue_order_id]
        supports_order_scoped_history = (
            isinstance(getattr(exchange, "has", None), Mapping)
            and exchange.has.get("fetchOrderTrades") is True
        )
        if venue_orders and not supports_order_scoped_history:
            unresolved += len(venue_orders)

        for local_order in local_orders:
            if not local_order.venue_order_id:
                if local_order.status not in {"rejected", "not_submitted"}:
                    unresolved += 1
                continue
            if not supports_order_scoped_history:
                continue
            try:
                await lifecycle.refresh_order(
                    local_order.venue_order_id,
                    local_order.instrument_id,
                )
                refreshed = store.find_order(
                    venue="bybit",
                    venue_order_id=local_order.venue_order_id,
                )
                if refreshed is None:
                    unresolved += 1
                elif refreshed.client_order_id.startswith("external:"):
                    if refreshed.status in {"closed", "canceled", "rejected", "expired"}:
                        checked += 1
                    else:
                        unresolved += 1
                else:
                    checked += 1
            except Exception:  # noqa: BLE001 - any order lookup failure keeps recovery blocked.
                unresolved += 1

        # Take a fresh current-state snapshot after refreshing every known order.
        report = dict(await lifecycle.reconcile())
        report["complete"] = True
        report["history_complete"] = (
            (not venue_orders or supports_order_scoped_history) and unresolved == 0
        )
        report["local_orders_checked"] = checked
        report["unresolved_local_orders"] = unresolved
        account_safe, reason = verify_spot_recovery(
            report,
            store=store,
            venue="bybit",
            markets=markets,
            managed_symbols=settings.demo_trading_symbols,
        )
        safe = account_safe and recovery_is_safe(report)
        summary = {
            "scope": "bybit_demo_spot",
            "account_state_reconciled": safe,
            "history_method": "order-scoped fill history for every durable venue order plus clean-account bootstrap",
            "open_orders": len(report.get("open_orders", ())),
            "recent_fills": len(report.get("recent_fills", ())),
            "local_orders_checked": checked,
            "unresolved_local_orders": unresolved,
            "history_complete": report["history_complete"],
            "current_state_complete": report["complete"],
            "reason": reason if unresolved == 0 else f"{unresolved} local orders remain unresolved",
        }
        state = "READY" if safe else "SAFETY_HOLD"
        enabled = safe and settings.demo_trading_enabled
        repository.save(
            state=state,
            recovery_complete=safe,
            report=summary,
            trading_enabled=enabled,
        )
        app.state.engine_state = state
        app.state.recovery_complete = safe
    except Exception as error:  # noqa: BLE001 - any recovery error keeps the runtime fail-closed.
        logger.exception("Demo account recovery failed; keeping SAFETY_HOLD")
        if app.state.market_adapter is not None:
            with suppress(Exception):
                await app.state.market_adapter.close()
            app.state.exchange = None
            app.state.market_adapter = None
            app.state.execution_adapter = None
            app.state.lifecycle = None
        repository.save(
            state="SAFETY_HOLD",
            recovery_complete=False,
            error_code=type(error).__name__,
            trading_enabled=False,
        )
        app.state.engine_state = "SAFETY_HOLD"
        app.state.recovery_complete = False


async def _monitor_loop(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(app.state.settings.monitor_interval_seconds)
        async with app.state.recovery_lock:
            try:
                _refresh_market_universe(app)
            except Exception as error:  # noqa: BLE001 - stale cloud data disables trading.
                logger.exception("Market-universe refresh failed; disabling trading")
                app.state.market_universe_snapshot = None
                app.state.market_universe_summary = None
                app.state.engine_state = "WAITING_FOR_MARKET_UNIVERSE"
                app.state.recovery_complete = False
                app.state.repository.save(
                    state="WAITING_FOR_MARKET_UNIVERSE",
                    recovery_complete=False,
                    error_code=type(error).__name__,
                    trading_enabled=False,
                )
                continue
            await _perform_recovery(app)


async def _trading_loop(app: FastAPI) -> None:
    settings: RuntimeSettings = app.state.settings
    repository: RuntimeRepository = app.state.repository
    while True:
        await asyncio.sleep(settings.trading_poll_interval_seconds)
        try:
            async with app.state.recovery_lock:
                # Re-check all gates after acquiring the recovery lock.
                snapshot = repository.read()
                if (
                    not settings.demo_trading_enabled
                    or app.state.engine_state != "READY"
                    or not app.state.recovery_complete
                    or not snapshot
                    or snapshot["state"] != "READY"
                    or snapshot["trading_enabled"] is not True
                    or snapshot["recovery_complete"] is not True
                    or app.state.market_universe_snapshot is None
                    or app.state.lifecycle is None
                ):
                    continue
                try:
                    result = await run_demo_trading_cycle(
                        exchange=app.state.exchange,
                        market_adapter=app.state.market_adapter,
                        lifecycle=app.state.lifecycle,
                        store=app.state.event_store,
                        market_universe=app.state.market_universe_snapshot,
                        last_processed=app.state.last_processed_candles,
                        risk_anchors=app.state.risk_anchors,
                        max_symbols=settings.max_trading_symbols,
                        allowed_symbols=settings.demo_trading_symbols,
                        max_order_notional=Decimal(settings.max_order_notional_usdt),
                        persist_progress=lambda progress: repository.save_metadata(
                            "last_processed_candles", progress
                        ),
                        persist_risk_anchors=lambda anchors: repository.save_metadata(
                            "risk_anchors", anchors
                        ),
                    )
                except Exception as error:  # noqa: BLE001 - trading/API/persistence errors halt submissions.
                    logger.exception("Demo trading cycle failed; closing exchange and entering SAFETY_HOLD")
                    if app.state.market_adapter is not None:
                        with suppress(Exception):
                            await app.state.market_adapter.close()
                    app.state.exchange = None
                    app.state.market_adapter = None
                    app.state.execution_adapter = None
                    app.state.lifecycle = None
                    app.state.engine_state = "SAFETY_HOLD"
                    app.state.recovery_complete = False
                    repository.save(
                        state="SAFETY_HOLD",
                        recovery_complete=False,
                        error_code=type(error).__name__,
                        trading_enabled=False,
                    )
                    continue

            logger.info("Demo trading cycle completed: evaluated=%s selected=%s outcomes=%s", result.get("symbols_evaluated"), result.get("selected_symbols"), len(result.get("outcomes", ())))
            app.state.last_processed_candles = result["last_processed"]
            app.state.risk_anchors = result["risk_anchors"]
            repository.save_metadata(
                "last_processed_candles",
                app.state.last_processed_candles,
            )
            repository.save_metadata("risk_anchors", app.state.risk_anchors)
            if result["outcomes"]:
                repository.save_metadata("last_trading_cycle", {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "outcomes": result["outcomes"],
                    "selected_symbols": result["selected_symbols"],
                })
        except Exception as error:  # noqa: BLE001 - persistence errors disable the runtime.
            logger.exception("Post-cycle persistence failed; disabling trading")
            async with app.state.recovery_lock:
                if app.state.market_adapter is not None:
                    with suppress(Exception):
                        await app.state.market_adapter.close()
                app.state.exchange = None
                app.state.market_adapter = None
                app.state.execution_adapter = None
                app.state.lifecycle = None
                app.state.engine_state = "SAFETY_HOLD"
                app.state.recovery_complete = False
                repository.save(
                    state="SAFETY_HOLD",
                    recovery_complete=False,
                    error_code=type(error).__name__,
                    trading_enabled=False,
                )


def create_app(settings_override: RuntimeSettings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = settings_override or RuntimeSettings.from_env()
        engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=1,
            pool_timeout=20,
            pool_recycle=1800,
            future=True,
        )
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        app.state.settings = settings
        app.state.object_store = (
            B2ObjectStore.from_env()
            if any(os.environ.get(name) for name in (
                "B2_ENDPOINT", "B2_BUCKET", "B2_KEY_ID", "B2_APPLICATION_KEY"
            ))
            else None
        )
        app.state.db_engine = engine
        app.state.repository = RuntimeRepository(engine)
        app.state.event_store = SqlAlchemyEventStore(settings.database_url, engine=engine)
        app.state.engine_state = "STARTING"
        app.state.recovery_complete = False
        app.state.recovery_lock = asyncio.Lock()
        app.state.market_universe_snapshot = None
        app.state.market_universe_summary = None
        app.state.exchange = None
        app.state.market_adapter = None
        app.state.execution_adapter = None
        app.state.lifecycle = None
        app.state.last_processed_candles = dict(
            app.state.repository.read_metadata("last_processed_candles", {}) or {}
        )
        app.state.risk_anchors = dict(
            app.state.repository.read_metadata("risk_anchors", {}) or {}
        )

        try:
            _refresh_market_universe(app)
        except Exception as error:  # noqa: BLE001 - invalid cloud snapshot disables readiness.
            app.state.engine_state = "WAITING_FOR_MARKET_UNIVERSE"
            app.state.repository.save(
                state="WAITING_FOR_MARKET_UNIVERSE",
                recovery_complete=False,
                error_code=type(error).__name__,
                startup=True,
                trading_enabled=False,
            )
        else:
            await _perform_recovery(app, startup=True)

        monitor = asyncio.create_task(_monitor_loop(app), name="demo-recovery-monitor")
        trader = asyncio.create_task(_trading_loop(app), name="bybit-demo-spot-trader")
        try:
            yield
        finally:
            for task in (trader, monitor):
                task.cancel()
            await asyncio.gather(trader, monitor, return_exceptions=True)
            if app.state.market_adapter is not None:
                with suppress(Exception):
                    await app.state.market_adapter.close()
            engine.dispose()

    app = FastAPI(title="Trading Engine Runtime", version="1.0.0", lifespan=lifespan)

    async def require_engine_token(
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> None:
        expected = request.app.state.settings.api_token
        supplied = authorization.removeprefix("Bearer ") if authorization else ""
        valid = authorization is not None and authorization.startswith("Bearer ")
        if not valid or not secrets.compare_digest(supplied, expected):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    @app.get("/healthz")
    async def healthz(request: Request):
        try:
            with request.app.state.db_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return Response(status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
        return {
            "status": "ok",
            "engine_state": request.app.state.engine_state,
            "recovery_complete": request.app.state.recovery_complete,
        }

    @app.get("/readyz")
    async def readyz(request: Request):
        snapshot = request.app.state.repository.read()
        if (
            not snapshot
            or snapshot["state"] != "READY"
            or not snapshot["recovery_complete"]
            or request.app.state.market_universe_snapshot is None
        ):
            return Response(status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
        return {"status": "ready", "mode": "demo"}

    @app.get("/v1/status", dependencies=[Depends(require_engine_token)])
    async def engine_status(request: Request):
        snapshot = request.app.state.repository.read() or {
            "mode": "demo",
            "state": request.app.state.engine_state,
            "trading_enabled": False,
            "recovery_complete": False,
        }
        snapshot["market_universe"] = request.app.state.market_universe_summary
        return snapshot

    @app.post("/v1/reconcile", dependencies=[Depends(require_engine_token)])
    async def reconcile(request: Request):
        async with request.app.state.recovery_lock:
            await _perform_recovery(request.app)
        return request.app.state.repository.read()

    return app


app = create_app()
