"""Low-footprint Bybit Demo Spot trading cycle with independent risk authorization."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from autotrader.engine.event_bus import EventBus
from autotrader.engine.events import EventType
from autotrader.engine.pipeline import TradingPipeline
from autotrader.engine.risk_gate import IndependentRiskGate
from autotrader.persistence.models import OrderRecord
from autotrader.persistence.store import SqlAlchemyEventStore
from autotrader.risk_policy import (
    AccountRiskSnapshot,
    PortfolioRiskLimits,
    PortfolioRiskPolicy,
)
from autotrader.strategy.ema_rsi_atr import EmaRsiAtrSpotStrategy

ZERO = Decimal(0)
ONE = Decimal(1)
DUST = Decimal("0.00000001")
QUOTE = "USDT"


def _decimal(value: Any, name: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name} is missing or invalid")
    result = value if isinstance(value, Decimal) else Decimal(str(value))
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


def _timestamp(value: Any, name: str) -> datetime:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} timestamp must be a numeric millisecond value")
    result = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    age = (datetime.now(timezone.utc) - result).total_seconds()
    if age < -1 or age > 10:
        raise ValueError(f"{name} ticker is stale")
    return result


def _candidate_symbols(snapshot: Mapping[str, Any], markets: Mapping[str, Any]) -> list[str]:
    group = (snapshot.get("groups") or {}).get("bybit:spot")
    if not isinstance(group, Mapping) or group.get("status") != "complete":
        raise RuntimeError("fresh Bybit Spot market-universe group is unavailable")
    candidates = group.get("candidates")
    if not isinstance(candidates, list):
        raise TypeError("Bybit Spot candidate list must be an array")
    symbols = []
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            continue
        symbol = candidate.get("symbol")
        market = markets.get(symbol) if isinstance(symbol, str) else None
        if (
            isinstance(market, Mapping)
            and market.get("spot") is True
            and market.get("active") is True
            and market.get("quote") == QUOTE
        ):
            symbols.append(symbol)
    if not symbols:
        raise RuntimeError("no active Bybit USDT Spot symbols are available")
    return sorted(set(symbols))


def verify_spot_recovery(
    report: Mapping[str, Any],
    *,
    store: SqlAlchemyEventStore,
    venue: str,
    markets: Mapping[str, Mapping[str, Any]],
    managed_symbols: Sequence[str] = ("BTC/USDT",),
) -> tuple[bool, str]:
    """Verify bot-owned Spot inventory while leaving unrelated account assets untouched."""
    if report.get("complete") is not True:
        return False, "venue current-state reconciliation is incomplete"
    if report.get("history_complete") is not True:
        return False, "venue order/fill history coverage is incomplete"
    if not isinstance(report.get("balances"), Mapping):
        return False, "venue balance snapshot is missing"
    orders = store.list_orders(venue=venue, limit=10_000)
    fills = store.list_fills(venue=venue, limit=10_000)
    protection_requests = store.read_after(
        limit=10_000,
        event_type=EventType.ORDER_PROTECTION_REQUESTED.value,
    )
    acknowledgements = store.read_after(
        limit=10_000,
        event_type=EventType.ORDER_ACKNOWLEDGED.value,
    )
    if (
        len(orders) >= 10_000
        or len(fills) >= 10_000
        or len(protection_requests) >= 10_000
        or len(acknowledgements) >= 10_000
    ):
        return False, "local order, fill, or execution history exceeded the reconciliation safety limit"

    known_protection_ids = {
        f"protection:{event.payload.get('proposal_id')}:{role}"
        for event in protection_requests
        for role in ("stop_loss", "take_profit", "oco")
        if isinstance(event.payload.get("proposal_id"), str)
    }
    acknowledged_by_venue_id: dict[str, str] = {}
    for event in acknowledgements:
        payload = event.payload or {}
        venue_order_id = payload.get("venue_order_id")
        proposal_id = payload.get("proposal_id")
        if not isinstance(venue_order_id, str) or not isinstance(proposal_id, str):
            continue
        try:
            acknowledged_by_venue_id[venue_order_id] = UUID(proposal_id).hex
        except ValueError:
            continue

    def is_engine_order(order: OrderRecord) -> bool:
        if order.client_order_id in known_protection_ids:
            return True
        if not order.venue_order_id:
            return False
        try:
            client_order_id = UUID(order.client_order_id).hex
        except (ValueError, TypeError):
            return False
        return acknowledged_by_venue_id.get(order.venue_order_id) == client_order_id

    def is_terminal_external_order(order: OrderRecord) -> bool:
        return (
            order.client_order_id.startswith("external:")
            and order.status in {"closed", "canceled", "rejected", "expired"}
        )

    managed_markets: dict[str, Mapping[str, Any]] = {}
    for symbol in managed_symbols:
        market = markets.get(symbol)
        if (
            isinstance(market, Mapping)
            and market.get("spot") is True
            and market.get("quote") == QUOTE
            and isinstance(market.get("base"), str)
        ):
            managed_markets[str(market["base"])] = market

    expected: dict[str, Decimal] = {}
    order_by_id = {row.id: row for row in orders}
    for fill in fills:
        order = order_by_id.get(fill.order_id)
        if order is None or order.side not in {"buy", "sell"}:
            return False, "a persisted fill has no matching order side"
        if not is_engine_order(order):
            if is_terminal_external_order(order):
                # Historical third-party fills are retained, but never attributed
                # to the bot's managed position or used to authorize an order.
                continue
            return False, "a persisted fill belongs to an unresolved external order"
        market = managed_markets.get(fill.instrument_id.split("/", 1)[0])
        if market is None or fill.instrument_id not in managed_symbols:
            return False, f"bot fill is outside the configured managed markets: {fill.instrument_id}"
        base = str(market["base"])
        signed = fill.quantity if order.side == "buy" else -fill.quantity
        expected[base] = expected.get(base, ZERO) + signed

    for order in orders:
        if order.venue_order_id is None and order.status not in {"rejected", "not_submitted"}:
            return False, "an order submission has an unknown venue outcome"
        if not is_engine_order(order) and not is_terminal_external_order(order):
            return False, "local history contains an unresolved order not owned by this trading engine"

    active_protection_roles: dict[str, set[str]] = {}
    for venue_order in report.get("open_orders", ()):
        venue_order_id = getattr(venue_order, "venue_order_id", None)
        if not venue_order_id:
            return False, "an open venue order has no identifier"
        local = store.find_order(venue=venue, venue_order_id=venue_order_id)
        if local is None or not is_engine_order(local):
            return False, "an open order is not owned by this trading engine; no durable acknowledgement proves ownership"
        if not local.client_order_id.startswith("protection:"):
            return False, "an entry order is still open; resolve it before starting new trades"
        _, _, role = local.client_order_id.split(":", 2)
        market = managed_markets.get(local.instrument_id.split("/", 1)[0])
        base = market.get("base") if isinstance(market, Mapping) else None
        if isinstance(base, str):
            roles = active_protection_roles.setdefault(base, set())
            if role == "oco":
                roles.update({"stop_loss", "take_profit"})
            else:
                roles.add(role)

    balances = report["balances"]
    for asset, raw_amount in balances.items():
        amount = _decimal(raw_amount, f"balance.{asset}")
        if asset == QUOTE or amount <= DUST:
            continue
        market = managed_markets.get(str(asset))
        if market is None:
            # Other assets belong to the existing account holder, not this
            # BTC/USDT-only engine. They remain untouched and outside bot risk.
            continue
        minimum_raw = ((market.get("limits") or {}).get("amount") or {}).get("min")
        minimum = _decimal(minimum_raw, f"{asset}.minimum_amount") if minimum_raw is not None else DUST
        tolerance = max(DUST, minimum, abs(expected.get(str(asset), ZERO)) * Decimal("0.002"))
        if abs(amount - expected.get(str(asset), ZERO)) > tolerance:
            return False, f"exchange balance for managed asset {asset} does not match bot-owned Demo fills"

    for asset, quantity in expected.items():
        if quantity < ZERO:
            return False, f"persisted bot fills imply a negative Spot balance for {asset}"
        actual = _decimal(balances.get(asset, ZERO), f"balance.{asset}")
        market = managed_markets[asset]
        minimum_raw = ((market.get("limits") or {}).get("amount") or {}).get("min")
        minimum = _decimal(minimum_raw, f"{asset}.minimum_amount") if minimum_raw is not None else DUST
        if abs(actual - quantity) > max(DUST, minimum, abs(quantity) * Decimal("0.002")):
            return False, f"persisted bot fills do not reconcile with the exchange balance for {asset}"
        if quantity > DUST and actual > DUST:
            roles = active_protection_roles.get(asset, set())
            if not {"stop_loss", "take_profit"}.issubset(roles):
                return False, f"active exchange-side TP/SL pair is not fully confirmed for {asset}"
    return True, "managed Spot balances and exchange-side TP/SL orders match durable bot records"

def _portfolio_values(
    balance: Mapping[str, Any],
    asset_prices: Mapping[str, Decimal],
    managed_assets: set[str],
    minimum_cost_by_asset: Mapping[str, Decimal],
) -> tuple[Mapping[str, Any], Decimal, Decimal, Decimal, int]:
    totals = balance.get("total") or {}
    free = balance.get("free") or {}
    available_quote = _decimal(free.get(QUOTE) or ZERO, "USDT free balance")
    # Use only quote cash and allowlisted bot positions for risk calculations.
    # Unrelated account holdings remain untouched and cannot inflate bot risk budget.
    equity = _decimal(totals.get(QUOTE) or ZERO, "USDT total balance")
    gross_exposure = ZERO
    open_positions = 0
    for asset in managed_assets:
        raw_amount = totals.get(asset)
        if raw_amount is None:
            continue
        amount = _decimal(raw_amount, f"balance.{asset}")
        if amount <= DUST:
            continue
        price = asset_prices.get(asset)
        if price is None:
            raise RuntimeError(f"cannot value managed Demo balance for {asset} in USDT")
        notional = amount * price
        equity += notional
        gross_exposure += notional
        if notional >= minimum_cost_by_asset.get(asset, ZERO):
            open_positions += 1
    return totals, available_quote, equity, gross_exposure, open_positions


async def _drain_events(bus: EventBus) -> None:
    async for _event in bus.consume():
        pass


async def run_demo_trading_cycle(
    *,
    exchange: Any,
    market_adapter: Any,
    lifecycle: Any,
    store: SqlAlchemyEventStore,
    market_universe: Mapping[str, Any],
    last_processed: dict[str, int],
    risk_anchors: dict[str, str],
    max_symbols: int = 10,
    allowed_symbols: Sequence[str] = ("BTC/USDT",),
    max_order_notional: Decimal = Decimal(10),
    persist_progress: Callable[[dict[str, int]], None] | None = None,
    persist_risk_anchors: Callable[[dict[str, str]], None] | None = None,
) -> dict[str, Any]:
    """Evaluate the most liquid Bybit USDT Spot pairs and submit at most one order per cycle."""
    markets = await exchange.load_markets()
    symbols = _candidate_symbols(market_universe, markets)
    allowlist = {item for item in allowed_symbols if isinstance(item, str) and item}
    if not allowlist:
        raise RuntimeError("Demo trading symbol allowlist is empty")
    symbols = [symbol for symbol in symbols if symbol in allowlist]
    if not symbols:
        raise RuntimeError("no allowlisted Bybit Spot symbols are available in the market universe")
    tickers = await exchange.fetch_tickers(symbols)
    ranked: list[tuple[Decimal, str]] = []
    for symbol in symbols:
        ticker = tickers.get(symbol) or {}
        volume = ticker.get("quoteVolume")
        if volume is None and ticker.get("baseVolume") is not None and ticker.get("last") is not None:
            volume = _decimal(ticker["baseVolume"], "baseVolume") * _decimal(ticker["last"], "last")
        if volume is not None:
            quote_volume = _decimal(volume, "quoteVolume")
            if quote_volume > ZERO:
                ranked.append((quote_volume, symbol))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    if isinstance(max_symbols, bool) or not isinstance(max_symbols, int) or not 1 <= max_symbols <= 25:
        raise ValueError("max_symbols must be between 1 and 25")
    selected = [symbol for _, symbol in ranked[:max_symbols]]
    if not selected:
        raise RuntimeError("Bybit returned no liquid USDT Spot tickers")

    balance = await exchange.fetch_balance()
    now = datetime.now(timezone.utc)
    account_state_at = datetime.now(timezone.utc)

    managed_markets = {
        symbol: markets[symbol]
        for symbol in allowlist
        if symbol in markets
        and markets[symbol].get("spot") is True
        and markets[symbol].get("quote") == QUOTE
        and isinstance(markets[symbol].get("base"), str)
    }
    managed_assets = {str(market["base"]) for market in managed_markets.values()}
    asset_prices: dict[str, Decimal] = {}
    minimum_cost_by_asset: dict[str, Decimal] = {}
    for symbol, market in managed_markets.items():
        base = str(market["base"])
        ticker = tickers.get(symbol)
        if ticker and ticker.get("last") is not None:
            asset_price = _decimal(ticker["last"], f"{symbol}.last")
            if asset_price > ZERO:
                asset_prices[base] = asset_price
        minimum_cost = ((market.get("limits") or {}).get("cost") or {}).get("min")
        if minimum_cost is not None:
            minimum_cost_by_asset[base] = _decimal(minimum_cost, f"{symbol}.minimum_cost")

    totals, available_quote, equity, gross_exposure, open_positions = _portfolio_values(
        balance, asset_prices, managed_assets, minimum_cost_by_asset
    )

    if equity <= ZERO:
        raise RuntimeError("Demo account equity is zero; refusing to run the strategy")

    day = now.date().isoformat()
    stored_day = risk_anchors.get("utc_day")
    day_start = (
        _decimal(risk_anchors.get("daily_start_equity"), "daily_start_equity")
        if stored_day == day and risk_anchors.get("daily_start_equity") else equity
    )
    previous_peak = (
        _decimal(risk_anchors.get("peak_equity"), "peak_equity")
        if risk_anchors.get("peak_equity") else equity
    )
    peak_equity = max(previous_peak, equity)
    next_anchors = {
        "utc_day": day,
        "daily_start_equity": str(day_start),
        "peak_equity": str(peak_equity),
    }
    if persist_risk_anchors is not None:
        persist_risk_anchors(dict(next_anchors))

    strategy = EmaRsiAtrSpotStrategy(max_order_notional=max_order_notional)
    policy = PortfolioRiskPolicy(
        PortfolioRiskLimits(
            max_order_notional=max_order_notional,
            max_position_notional=max_order_notional * Decimal(2),
            max_total_exposure=max_order_notional * Decimal(2),
            max_open_positions=1,
            max_account_state_age_seconds=30,
        ),
        version="spot-risk-v1",
    )
    outcomes: list[dict[str, Any]] = []
    processed = dict(last_processed)

    for symbol in selected:
        ticker = tickers.get(symbol) or {}
        try:
            price = _decimal(ticker.get("last"), f"{symbol}.last")
            market_at = _timestamp(ticker.get("timestamp"), f"{symbol}")
        except (ValueError, TypeError):
            continue
        if price <= ZERO:
            continue
        candles = await exchange.fetch_ohlcv(symbol, timeframe="5m", limit=100)
        if not isinstance(candles, Sequence) or len(candles) < 53:
            continue
        closed_candles = candles[:-1]
        candle_timestamp = int(closed_candles[-1][0])
        if candle_timestamp <= processed.get(symbol, 0):
            continue

        market = markets[symbol]
        market_metadata = market_adapter._market_record(symbol, market)
        base = market.get("base")
        if not isinstance(base, str) or not base:
            continue
        position_quantity = _decimal(totals.get(base) or ZERO, f"{base}.total")
        minimum_quantity_raw = ((market.get("limits") or {}).get("amount") or {}).get("min")
        minimum_quantity = (
            _decimal(minimum_quantity_raw, f"{symbol}.minimum_quantity")
            if minimum_quantity_raw is not None else DUST
        )
        if position_quantity < minimum_quantity:
            position_quantity = ZERO
        current_exposure = position_quantity * price
        snapshot = AccountRiskSnapshot(
            instrument_id=symbol,
            equity=equity,
            available_margin=max(available_quote, DUST),
            gross_exposure=gross_exposure,
            current_instrument_exposure=current_exposure,
            current_instrument_quantity=position_quantity,
            open_positions=open_positions,
            leverage=ONE,
            daily_start_equity=day_start,
            peak_equity=peak_equity,
            mark_price=price,
            contract_multiplier=ONE,
            market_data_at=market_at,
            account_state_at=account_state_at,
            account_mode="demo",
            trading_enabled=True,
            emergency_stop=False,
            market_metadata=market_metadata,
        )
        proposal_snapshot = {
            "symbol": symbol,
            "candles": closed_candles,
            "mark_price": price,
            "ask": ticker.get("ask"),
            "position_quantity": position_quantity,
            "equity": equity,
            "available_quote": available_quote,
        }
        # Persist the candle checkpoint before any possible exchange side effect.
        # A crash after order submission therefore cannot replay the same signal.
        processed[symbol] = candle_timestamp
        if persist_progress is not None:
            persist_progress(dict(processed))

        bus = EventBus(maxsize=100)
        consumer = asyncio.create_task(_drain_events(bus))
        pipeline = TradingPipeline(
            strategy=strategy,
            risk_gate=IndependentRiskGate.from_portfolio_policy(policy),
            execution=lifecycle,
            events=bus,
            event_store=store,
            require_startup_reconciliation=False,
        )
        try:
            result = await pipeline.process_snapshot(proposal_snapshot, snapshot)
        finally:
            bus.close()
            await consumer
        if result:
            outcomes.extend({
                "symbol": symbol,
                "approved": item.approved,
                "reason": item.reason,
                "venue_order_id": item.venue_order_id,
                "quantity": str(item.approved_quantity) if item.approved_quantity is not None else None,
            } for item in result)
            if any(item.approved for item in result):
                for item in result:
                    if item.approved and item.venue_order_id:
                        await lifecycle.refresh_order(item.venue_order_id, symbol)
                post_entry_report = dict(await lifecycle.reconcile())
                post_entry_report["complete"] = True
                post_entry_report["history_complete"] = (
                    isinstance(getattr(exchange, "has", None), Mapping)
                    and exchange.has.get("fetchOrderTrades") is True
                )
                post_entry_safe, post_entry_reason = verify_spot_recovery(
                    post_entry_report,
                    store=store,
                    venue="bybit",
                    markets=markets,
                )
                if not post_entry_safe:
                    raise RuntimeError(
                        f"post-entry Demo reconciliation did not confirm the position and TP/SL: "
                        f"{post_entry_reason}"
                    )
                break

    return {
        "outcomes": outcomes,
        "last_processed": processed,
        "risk_anchors": next_anchors,
        "symbols_evaluated": len(selected),
        "selected_symbols": selected,
    }
