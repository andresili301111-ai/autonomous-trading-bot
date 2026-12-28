"""Authenticated FastAPI host for automatic Demo recovery and health monitoring.

This service deliberately exposes no order-placement endpoint. Trading remains
held until the exchange adapter can prove complete restart reconciliation.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
import secrets
import os
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from autotrader.execution.ccxt_demo import CCXTDemoExecutionAdapter
from autotrader.execution.coordinator import ExecutionCoordinator
from autotrader.execution.lifecycle import DemoOrderLifecycle
from autotrader.persistence.models import EngineRuntimeState
from autotrader.persistence.store import SqlAlchemyEventStore
from autotrader.runtime.recovery import (
    BybitDemoReadAdapter,
    recovery_is_safe,
    summarize_recovery_report,
)
from autotrader.runtime.settings import RuntimeSettings
from autotrader.runtime.market_universe import load_market_universe_snapshot
from autotrader.storage.b2 import B2ObjectStore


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
                    id="primary", mode="demo", state=state, trading_enabled=trading_enabled,
                    recovery_complete=recovery_complete, report=report or {},
                    last_error_code=error_code, last_startup_at=now,
                    last_reconciled_at=now if report is not None else None, updated_at=now,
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
                row.last_reconciled_at = now if report is not None else row.last_reconciled_at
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

    def read_metadata(self, key: str, default: Any = None) -> Any:
        snapshot = self.read()
        if not snapshot:
            return default
        return (snapshot.get("report") or {}).get(key, default)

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


async def _create_bybit_demo_exchange(settings: RuntimeSettings):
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
        # This must be the first exchange configuration/API call. No live-mode path exists.
        exchange.enable_demo_trading(True)
    except Exception:
        await exchange.close()
        raise
    return exchange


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
            if group.get("status") == "complete"
        ),
    }
    app.state.market_universe_summary = summary
    return summary


async def _perform_recovery(app: FastAPI, *, startup: bool = False) -> None:
    settings: RuntimeSettings = app.state.settings
    repository: RuntimeRepository = app.state.repository
    if not settings.bybit_demo_api_key:
        repository.save(
            state="WAITING_FOR_DEMO_CREDENTIALS",
            recovery_complete=False,
            startup=startup,
        )
        app.state.engine_state = "WAITING_FOR_DEMO_CREDENTIALS"
        return
    app.state.engine_state = "RECOVERING"
    repository.save(state="RECOVERING", recovery_complete=False, startup=startup)
    exchange = None
    try:
        exchange = await _create_bybit_demo_exchange(settings)
        adapter = BybitDemoReadAdapter(exchange)
        execution = CCXTDemoExecutionAdapter(adapter)
        store: SqlAlchemyEventStore = app.state.event_store
        lifecycle = DemoOrderLifecycle(
            ExecutionCoordinator(execution), store, venue="bybit", account_id="bybit-demo"
        )
        report = dict(await lifecycle.reconcile())
        local_orders = store.list_orders(venue="bybit", limit=1000)
        checked_orders = 0
        unresolved_orders = 0
        for local_order in local_orders:
            if not local_order.venue_order_id:
                if local_order.status not in {"rejected", "not_submitted"}:
                    unresolved_orders += 1
                continue
            try:
                await lifecycle.refresh_order(local_order.venue_order_id, local_order.instrument_id)
                checked_orders += 1
            except Exception:  # noqa: BLE001 - any order lookup failure keeps recovery blocked.
                unresolved_orders += 1
        report["local_orders_checked"] = checked_orders
        report["unresolved_local_orders"] = unresolved_orders
        summary = summarize_recovery_report(report)
        safe = recovery_is_safe(report)
        state = "READY" if safe else "SAFETY_HOLD"
        repository.save(state=state, recovery_complete=safe, report=summary)
        app.state.engine_state = state
    except Exception as error:  # noqa: BLE001 - all venue failures must fail closed.
        repository.save(
            state="SAFETY_HOLD", recovery_complete=False, error_code=type(error).__name__
        )
        app.state.engine_state = "SAFETY_HOLD"
    finally:
        if exchange is not None:
            with suppress(Exception):
                await exchange.close()


async def _monitor_loop(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(app.state.settings.monitor_interval_seconds)
        try:
            _refresh_market_universe(app)
        except Exception as error:  # noqa: BLE001 - stale/missing cloud data blocks readiness.
            app.state.market_universe_snapshot = None
            app.state.market_universe_summary = None
            app.state.engine_state = "WAITING_FOR_MARKET_UNIVERSE"
            app.state.repository.save(
                state="WAITING_FOR_MARKET_UNIVERSE",
                recovery_complete=False,
                error_code=type(error).__name__,
            )
            continue
        async with app.state.recovery_lock:
            await _perform_recovery(app)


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
        # Render runs Alembic before Uvicorn; create_all is not a migration strategy.
        app.state.settings = settings
        # The Mac consumes the cloud-produced market universe; no local exchange-wide scan.
        app.state.object_store = (
            B2ObjectStore.from_env()
            if any(os.environ.get(name) for name in (
                "B2_ENDPOINT", "B2_BUCKET", "B2_KEY_ID", "B2_APPLICATION_KEY"
            ))
            else None
        )
        app.state.market_universe_snapshot = None
        app.state.market_universe_summary = None
        app.state.db_engine = engine
        app.state.repository = RuntimeRepository(engine)
        app.state.event_store = SqlAlchemyEventStore(settings.database_url, engine=engine)
        app.state.engine_state = "STARTING"
        app.state.recovery_lock = asyncio.Lock()
        try:
            _refresh_market_universe(app)
        except Exception as error:  # noqa: BLE001 - no fresh cloud universe means no readiness.
            app.state.engine_state = "WAITING_FOR_MARKET_UNIVERSE"
            app.state.repository.save(
                state="WAITING_FOR_MARKET_UNIVERSE",
                recovery_complete=False,
                error_code=type(error).__name__,
                startup=True,
            )
        else:
            await _perform_recovery(app, startup=True)
        monitor = asyncio.create_task(_monitor_loop(app), name="demo-recovery-monitor")
        try:
            yield
        finally:
            monitor.cancel()
            with suppress(asyncio.CancelledError):
                await monitor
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
        return {"status": "ok", "engine_state": request.app.state.engine_state}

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
            "mode": "demo", "state": request.app.state.engine_state,
            "trading_enabled": False, "recovery_complete": False,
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
