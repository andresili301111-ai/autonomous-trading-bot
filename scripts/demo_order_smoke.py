"""Manually-run Demo-only post-only order/cancel smoke for Binance, Bybit and OKX."""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from decimal import Decimal

from autotrader.contracts import Side
from autotrader.engine.signals import ExecutionAuthorization, SignalProposal
from autotrader.exchanges import (
    BinanceFuturesDemoAdapter,
    BinanceSpotDemoAdapter,
    BybitDerivativesDemoAdapter,
    BybitSpotDemoAdapter,
    DemoCredentials,
    OKXDerivativesDemoAdapter,
    OKXSpotDemoAdapter,
)
from autotrader.execution.ccxt_demo import CCXTDemoExecutionAdapter
from autotrader.order_constraints import check_order_constraints


def _adapters(market_type: str):
    derivative = market_type == "swap"
    return (
        (
            "binance",
            BinanceFuturesDemoAdapter if derivative else BinanceSpotDemoAdapter,
            ("BINANCE_DEMO_API_KEY", "BINANCE_DEMO_API_SECRET"),
        ),
        (
            "bybit",
            BybitDerivativesDemoAdapter if derivative else BybitSpotDemoAdapter,
            ("BYBIT_DEMO_API_KEY", "BYBIT_DEMO_API_SECRET"),
        ),
        (
            "okx",
            OKXDerivativesDemoAdapter if derivative else OKXSpotDemoAdapter,
            ("OKX_DEMO_API_KEY", "OKX_DEMO_API_SECRET", "OKX_DEMO_API_PASSPHRASE"),
        ),
    )


def _choose_market(markets, requested_symbol: str, derivative: bool):
    if requested_symbol:
        for market in markets:
            if market["symbol"] == requested_symbol:
                if market.get("active") is not True:
                    raise LookupError(f"configured Demo test market is inactive: {requested_symbol}")
                return market
        raise LookupError(f"configured Demo test symbol is not listed: {requested_symbol}")
    preferred = "BTC/USDT:USDT" if derivative else "BTC/USDT"
    for market in markets:
        if market["symbol"] == preferred and market.get("active") is True:
            return market
    for market in markets:
        if market.get("active") is True and market.get("quote") == "USDT":
            if derivative and market.get("linear") is True and market.get("inverse") is False:
                return market
            if not derivative and market.get("spot") is True:
                return market
    raise LookupError("no active USDT Demo market is available")


async def _smoke_one(venue: str, adapter_class, credentials, *, derivative: bool) -> None:
    market_adapter = adapter_class(credentials=credentials)
    execution = None
    venue_order_id = None
    client_order_id = None
    symbol = None
    try:
        markets = await market_adapter.fetch_markets()
        requested = os.getenv(f"{venue.upper()}_DEMO_TEST_SYMBOL", "")
        market = _choose_market(markets, requested, derivative)
        symbol = str(market["symbol"])
        ticker = await market_adapter.fetch_ticker(symbol)
        raw_reference = ticker.get("bid") or ticker.get("last") or ticker.get("ask")
        if raw_reference is None:
            raise RuntimeError(f"{venue} returned no usable Demo reference price")
        reference = Decimal(str(raw_reference))
        if not reference.is_finite() or reference <= 0:
            raise RuntimeError(f"{venue} returned an invalid Demo reference price")

        price = Decimal(str(market_adapter.exchange.price_to_precision(
            symbol, format(reference * Decimal("0.995"), "f")
        )))
        if derivative:
            if market.get("linear") is not True or market.get("inverse") is not False:
                raise RuntimeError(f"{venue} selected a non-linear derivative market")
            contract_size = Decimal(str(market["contractSize"]))
        else:
            contract_size = Decimal(1)

        amount_limits = market.get("limits", {}).get("amount", {})
        cost_limits = market.get("limits", {}).get("cost", {})
        min_amount = amount_limits.get("min")
        min_cost = cost_limits.get("min")
        if min_amount is None or min_cost is None:
            raise RuntimeError(f"{venue} does not publish known minimum amount and cost")
        amount = max(
            Decimal(str(min_amount)),
            (Decimal(str(min_cost)) * Decimal("1.1")) / (price * contract_size),
        )
        amount = Decimal(str(market_adapter.exchange.amount_to_precision(
            symbol, format(amount, "f")
        )))
        max_quote_cost = Decimal(os.getenv("DEMO_MAX_QUOTE_COST", "10"))
        estimated_cost = amount * price * contract_size
        if estimated_cost > max_quote_cost:
            raise RuntimeError(
                f"{venue} minimum order notional {estimated_cost} exceeds configured Demo cap {max_quote_cost}"
            )
        constraints = check_order_constraints(
            market,
            amount=amount,
            price=price,
            contract_multiplier=contract_size,
        )
        if not constraints.accepted:
            raise RuntimeError(f"{venue} Demo preflight rejected: {constraints.violations}")

        proposal = SignalProposal(
            instrument_id=symbol,
            side=Side.BUY,
            proposed_quantity=amount,
            confidence=Decimal(1),
            model_id="manual-demo-integration-smoke",
            feature_timestamp=datetime.now(timezone.utc),
            rationale="manual post-only Demo create/cancel integration test",
            order_type="limit",
            limit_price=price,
            time_in_force="GTC",
            post_only=True,
            leverage=Decimal(1) if derivative else None,
            margin_mode="cross",
        )
        authorization = ExecutionAuthorization.issue(
            proposal,
            amount,
            "demo-integration-smoke-v1",
            reference_price=reference,
        )
        client_order_id = authorization.proposal_id.hex
        execution = CCXTDemoExecutionAdapter(market_adapter)
        venue_order_id = await execution.submit(authorization)
        try:
            final_order = await execution.cancel_order(venue_order_id, symbol)
        except Exception:  # noqa: BLE001 - cancellation may have succeeded despite an error.
            # The post-only order may have filled before cancellation; query its final state.
            final_order = await execution.fetch_order(venue_order_id, symbol)
        if final_order.status not in {"canceled", "cancelled", "closed", "expired", "rejected"}:
            raise RuntimeError(
                f"{venue} Demo order did not reach a terminal/cancelled state: {final_order.status}"
            )
        fills = await execution.fetch_my_trades(symbol, limit=1000)
        print(
            f"{venue} {market_adapter.market_type}: PASS "
            f"symbol={symbol} order_id={venue_order_id} "
            f"status={final_order.status} filled={final_order.filled} "
            f"recent_fills={len(fills)}"
        )
    finally:
        if execution is not None and symbol is not None:
            try:
                if venue_order_id is not None:
                    current = await execution.fetch_order(venue_order_id, symbol)
                    if current.status not in {"canceled", "cancelled", "closed", "expired", "rejected"}:
                        await execution.cancel_order(venue_order_id, symbol)
                elif client_order_id is not None:
                    # Recover an accepted order if create_order timed out before returning its venue ID.
                    open_orders = await market_adapter.exchange.fetch_open_orders(symbol)
                    for order in open_orders:
                        if str(order.get("clientOrderId") or order.get("client_order_id") or "") == client_order_id:
                            await execution.cancel_order(str(order["id"]), symbol)
            except Exception:  # noqa: BLE001 - cleanup is best effort after an ambiguous outcome.
                print(f"{venue} {market_adapter.market_type}: WARNING best-effort cancellation could not be confirmed")
        await market_adapter.close()


async def main() -> None:
    market_type = os.getenv("DEMO_MARKET_TYPE", "spot").lower()
    if market_type not in {"spot", "swap"}:
        raise ValueError("DEMO_MARKET_TYPE must be spot or swap")
    derivative = market_type == "swap"
    failures: list[str] = []
    for venue, adapter_class, secret_names in _adapters(market_type):
        secret_values = [os.getenv(name) for name in secret_names]
        if any(not value for value in secret_values):
            missing = [name for name, value in zip(secret_names, secret_values, strict=True) if not value]
            failures.append(f"{venue}: missing secrets: {', '.join(missing)}")
            print(f"{venue} {market_type}: SKIP (required Demo secrets are missing)")
            continue
        credentials = DemoCredentials(
            secret_values[0],
            secret_values[1],
            secret_values[2] if len(secret_values) > 2 else None,
        )
        try:
            await _smoke_one(venue, adapter_class, credentials, derivative=derivative)
        except Exception as error:  # noqa: BLE001 - report each venue independently.
            failures.append(f"{venue}: {type(error).__name__}: {error}")
            print(f"{venue} {market_type}: FAIL ({type(error).__name__})")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    asyncio.run(main())
