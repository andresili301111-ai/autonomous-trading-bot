"""Low-footprint Bybit Demo Spot trading cycle with independent risk authorization."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from autotrader.engine.event_bus import EventBus
from autotrader.engine.pipeline import TradingPipeline
from autotrader.engine.risk_gate import IndependentRiskGate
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
) -> tuple[bool, str]:
    """Release the startup hold only when every material Spot balance is explained by durable fills."""
    if not isinstance(report.get("balances"), Mapping):
        return False, "venue balance snapshot is missing"
    orders = store.list_orders(venue=venue, limit=10_000)
    fills = store.list_fills(venue=venue, limit=10_000)
    if len(orders) >= 10_000 or len(fills) >= 10_000:
        return False, "local order or fill history exceeded the reconciliation safety limit"

    order_by_id = {row.id: row for row in orders}
    base_by_asset: dict[str, Mapping[str, Any]] = {}
    for market in markets.values():
        if market.get("spot") is True and market.get("quote") == QUOTE:
            base = market.get("base")
            if isinstance(base, str) and base:
                base_by_asset[base] = market

    expected: dict[str, Decimal] = {}
    external_net: dict[str, Decimal] = {}
    for fill in fills:
        order = order_by_id.get(fill.order_id)
        if order is None or order.side not in {"buy", "sell"}:
            return False, "a persisted fill has no matching order side"
        market = markets.get(fill.instrument_id)
        if not isinstance(market, Mapping) or market.get("quote") != QUOTE:
            return False, f"fill market metadata is unavailable for {fill.instrument_id}"
        base = market.get("base")
        if not isinstance(base, str) or not base:
            return False, f"fill base currency is unavailable for {fill.instrument_id}"
        signed = fill.quantity if order.side == "buy" else -fill.quantity
        expected[base] = expected.get(base, ZERO) + signed
        try:
            UUID(hex=order.client_order_id)
        except (ValueError, TypeError):
            external_net[base] = external_net.get(base, ZERO) + signed

    for order in orders:
        if order.venue_order_id is None and order.status not in {"rejected", "not_submitted"}:
            return False, "an order submission has an unknown venue outcome"
    for venue_order in report.get("open_orders", ()):
        venue_order_id = getattr(venue_order, "venue_order_id", None)
        if not venue_order_id:
            return False, "an open venue order has no identifier"
        local = store.find_order(venue=venue, venue_order_id=venue_order_id)
        if local is None:
            return False, "an open order is not owned by this trading engine"
        try:
            UUID(hex=local.client_order_id)
        except (ValueError, TypeError):
            return False, "an open order is not owned by this trading engine"

    balances = report["balances"]
    for asset, raw_amount in balances.items():
        amount = _decimal(raw_amount, f"balance.{asset}")
        if asset == QUOTE or amount <= DUST:
            continue
        market = base_by_asset.get(str(asset))
        if market is None:
            return False, f"unvalued or unsupported Spot asset balance: {asset}"
        minimum_raw = ((market.get("limits") or {}).get("amount") or {}).get("min")
        minimum = _decimal(minimum_raw, f"{asset}.minimum_amount") if minimum_raw is not None else DUST
        tolerance = max(DUST, minimum / Decimal(2), abs(expected.get(str(asset), ZERO)) * Decimal("0.002"))
        if abs(amount - expected.get(str(asset), ZERO)) > tolerance:
            return False, f"exchange balance for {asset} does not match persisted Demo fills"

    for asset, quantity in external_net.items():
        if abs(quantity) > max(DUST, abs(expected.get(asset, ZERO)) * Decimal("0.002")):
            return False, f"open Spot exposure for {asset} includes external orders"

    for asset, quantity in expected.items():
        if quantity < ZERO:
            return False, f"persisted fills imply a negative Spot balance for {asset}"
        actual = _decimal(balances.get(asset, ZERO), f"balance.{asset}")
        if abs(actual - quantity) > max(DUST, abs(quantity) * Decimal("0.002")):
            return False, f"persisted fills do not reconcile with the exchange balance for {asset}"
    return True, "Spot balances match durable order and fill history"


def _portfolio_values(
    balance: Mapping[str, Any],
    asset_prices: Mapping[str, Decimal],
) -> tuple[Mapping[str, Any], Decimal, Decimal, Decimal, int]:
    totals = balance.get("total") or {}
    free = balance.get("free") or {}
    available_quote = _decimal(free.get(QUOTE) or ZERO, "USDT free balance")
    equity = _decimal(totals.get(QUOTE) or ZERO, "USDT total balance")
    gross_exposure = ZERO
    open_positions = 0
    for asset, raw_amount in totals.items():
        if asset == QUOTE:
            continue
        if raw_amount is None:
            continue
        amount = _decimal(raw_amount, f"balance.{asset}")
        if amount <= DUST:
            continue
        price = asset_prices.get(str(asset))
        if price is None:
            raise RuntimeError(f"cannot value existing Demo balance for {asset} in USDT")
        notional = amount * price
        equity += notional
        gross_exposure += notional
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
    max_order_notional: Decimal = Decimal("10"),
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

    asset_prices: dict[str, Decimal] = {}
    for market in markets.values():
        if market.get("spot") is True and market.get("quote") == QUOTE:
            base = market.get("base")
            symbol = market.get("symbol")
            if isinstance(base, str) and base and isinstance(symbol, str):
                ticker = tickers.get(symbol)
                if ticker and ticker.get("last") is not None:
                    asset_price = _decimal(ticker["last"], f"{symbol}.last")
                    if asset_price > ZERO:
                        asset_prices[base] = asset_price

    totals, available_quote, equity, gross_exposure, open_positions = _portfolio_values(
        balance, asset_prices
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
            max_position_notional=max_order_notional * Decimal("2"),
            max_total_exposure=max_order_notional * Decimal("2"),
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
        if position_quantity <= DUST:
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

        # Bybit Spot reserves assets for its paired TP/SL OCO. Cancel those
        # bot-owned triggers before an EMA-cross exit, then re-read the account.
        preflight_proposals = await strategy.propose(proposal_snapshot)
        if (
            preflight_proposals
            and preflight_proposals[0].side.value == "sell"
            and position_quantity > DUST
        ):
            minimum_raw = ((market_metadata.get("limits") or {}).get("amount") or {}).get("min")
            minimum_amount = _decimal(minimum_raw, f"{symbol}.minimum_amount") if minimum_raw is not None else DUST
            minimum_cost_raw = ((market_metadata.get("limits") or {}).get("cost") or {}).get("min")
            minimum_cost = _decimal(minimum_cost_raw, f"{symbol}.minimum_cost") if minimum_cost_raw is not None else ZERO
            if position_quantity < minimum_amount or position_quantity * price < minimum_cost:
                processed[symbol] = candle_timestamp
                if persist_progress is not None:
                    persist_progress(dict(processed))
                continue
            tpsl_orders = await exchange.fetch_open_orders(
                symbol,
                None,
                None,
                {"orderFilter": "tpslOrder"},
            )
            for tpsl_order in tpsl_orders:
                trigger_id = tpsl_order.get("id")
                info = tpsl_order.get("info") or {}
                client_id = tpsl_order.get("clientOrderId") or info.get("orderLinkId")
                if not trigger_id:
                    raise RuntimeError("Bybit TP/SL order has no venue identifier")
                try:
                    UUID(hex=str(client_id))
                except (ValueError, TypeError):
                    raise RuntimeError("refusing to cancel an unrecognized Spot TP/SL order") from None
                await lifecycle.cancel_trigger_order(str(trigger_id), symbol)

            balance = await exchange.fetch_balance()
            fresh_ticker = await exchange.fetch_ticker(symbol)
            price = _decimal(fresh_ticker.get("last"), f"{symbol}.last")
            market_at = _timestamp(fresh_ticker.get("timestamp"), f"{symbol}")
            asset_prices[base] = price
            totals, available_quote, equity, gross_exposure, open_positions = _portfolio_values(
                balance, asset_prices
            )
            position_quantity = _decimal(totals.get(base) or ZERO, f"{base}.total")
            free_base = _decimal((balance.get("free") or {}).get(base) or ZERO, f"{base}.free")
            if position_quantity <= DUST:
                continue
            if free_base + DUST < position_quantity:
                raise RuntimeError("Spot position remains reserved after TP/SL cancellation")
            account_state_at = datetime.now(timezone.utc)
            peak_equity = max(peak_equity, equity)
            next_anchors["peak_equity"] = str(peak_equity)
            if persist_risk_anchors is not None:
                persist_risk_anchors(dict(next_anchors))
            snapshot = replace(
                snapshot,
                equity=equity,
                available_margin=max(available_quote, DUST),
                gross_exposure=gross_exposure,
                current_instrument_exposure=position_quantity * price,
                current_instrument_quantity=position_quantity,
                open_positions=open_positions,
                peak_equity=peak_equity,
                mark_price=price,
                market_data_at=market_at,
                account_state_at=account_state_at,
            )
            proposal_snapshot["mark_price"] = price
            proposal_snapshot["ask"] = fresh_ticker.get("ask")
            proposal_snapshot["position_quantity"] = position_quantity
            proposal_snapshot["equity"] = equity
            proposal_snapshot["available_quote"] = available_quote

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
                break

    return {
        "outcomes": outcomes,
        "last_processed": processed,
        "risk_anchors": next_anchors,
        "symbols_evaluated": len(selected),
        "selected_symbols": selected,
    }
