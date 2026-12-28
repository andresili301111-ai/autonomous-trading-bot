"""Demo-only CCXT execution adapter with order and fill lifecycle reads.

The read-only exchange adapter remains separate. This wrapper is the only layer
that exposes create/cancel operations, and it refuses adapters without explicit
Demo credentials and Demo account mode.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from autotrader.engine.signals import AccountMode, ExecutionAuthorization
from autotrader.execution.errors import DefinitiveDemoOrderRejection, OrderNotSubmitted
from autotrader.order_constraints import check_order_constraints


def _decimal(value: Any, field: str, *, optional: bool = False) -> Decimal | None:
    if value is None and optional:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{field} must be a numeric value")
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{field} is not a valid decimal value") from error
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


@dataclass(frozen=True, slots=True)
class DemoOrderSnapshot:
    venue_order_id: str
    client_order_id: str | None
    symbol: str
    side: str
    order_type: str
    status: str
    amount: Decimal
    filled: Decimal
    remaining: Decimal
    average_price: Decimal | None
    cost: Decimal | None
    timestamp: datetime | None
    trigger_price: Decimal | None = None
    stop_loss_price: Decimal | None = None
    take_profit_price: Decimal | None = None
    order_filter: str | None = None
    info: Mapping[str, Any] | None = None

    @classmethod
    def from_ccxt(cls, order: Mapping[str, Any]) -> DemoOrderSnapshot:
        if not isinstance(order, Mapping):
            raise TypeError("CCXT order response must be a mapping")
        order_id = order.get("id")
        symbol = order.get("symbol")
        if order_id is None or not str(order_id):
            raise ValueError("CCXT order response did not contain a venue order id")
        order_id = str(order_id)
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("CCXT order response did not contain a symbol")
        amount = _decimal(order.get("amount"), "order.amount")
        filled = _decimal(order.get("filled", 0), "order.filled")
        remaining_raw = order.get("remaining")
        remaining = (
            _decimal(remaining_raw, "order.remaining")
            if remaining_raw is not None
            else amount - filled
        )
        if amount is None or filled is None or remaining is None:
            raise ValueError("CCXT order response is missing amount state")
        if amount < 0 or filled < 0 or remaining < 0 or filled > amount:
            raise ValueError("CCXT order fill quantities are inconsistent")
        status = str(order.get("status") or "unknown").lower()
        if status == "open" and filled > 0 and remaining > 0:
            status = "partially_filled"
        average = _decimal(order.get("average"), "order.average", optional=True)
        cost = _decimal(order.get("cost"), "order.cost", optional=True)
        timestamp_value = order.get("timestamp")
        timestamp = (
            datetime.fromtimestamp(timestamp_value / 1000, tz=timezone.utc)
            if isinstance(timestamp_value, (int, float)) and not isinstance(timestamp_value, bool)
            else None
        )
        client_id = order.get("clientOrderId") or order.get("client_order_id")
        raw_info = order.get("info")
        info = dict(raw_info) if isinstance(raw_info, Mapping) else {}
        trigger_raw = (
            order.get("triggerPrice")
            or order.get("stopPrice")
            or info.get("triggerPrice")
        )
        trigger_price = _decimal(trigger_raw, "order.trigger_price", optional=True)
        stop_loss_price = _decimal(
            order.get("stopLoss") or info.get("stopLoss"),
            "order.stop_loss_price",
            optional=True,
        )
        take_profit_price = _decimal(
            order.get("takeProfit") or info.get("takeProfit"),
            "order.take_profit_price",
            optional=True,
        )
        order_filter_raw = info.get("stopOrderType") or info.get("orderFilter")
        order_filter = str(order_filter_raw).lower() if order_filter_raw else None
        return cls(
            venue_order_id=order_id,
            client_order_id=str(client_id) if client_id is not None else None,
            symbol=symbol,
            side=str(order.get("side") or "").lower(),
            order_type=str(order.get("type") or "").lower(),
            status=status,
            amount=amount,
            filled=filled,
            remaining=remaining,
            average_price=average,
            cost=cost,
            timestamp=timestamp,
            trigger_price=trigger_price,
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            order_filter=order_filter,
            info=info,
        )


class CCXTDemoExecutionAdapter:
    """Explicitly Demo-scoped order adapter wrapping a read-only CCXT adapter."""

    account_mode = AccountMode.DEMO

    def __init__(self, market_adapter: Any) -> None:
        if getattr(market_adapter, "account_mode", None) is not AccountMode.DEMO:
            raise ValueError("CCXT execution requires a Demo-scoped market adapter")
        if not callable(getattr(market_adapter, "_require_auth", None)):
            raise TypeError("market adapter must enforce authenticated Demo reads")
        market_adapter._require_auth()
        if not callable(getattr(market_adapter, "fetch_markets", None)):
            raise TypeError("market adapter must expose normalized market metadata")
        self.market_adapter = market_adapter
        self.exchange = market_adapter.exchange
        self.exchange_id = market_adapter.exchange_id
        self.market_type = market_adapter.market_type
        self._configuration_lock = asyncio.Lock()
        self._configured: set[tuple[str, str, str, str]] = set()
        self._submitted_protection: dict[str, dict[str, str]] = {}

    def _require_auth(self) -> None:
        if self.account_mode is not AccountMode.DEMO:
            raise PermissionError("Demo account mode is required")
        self.market_adapter._require_auth()

    def _format(self, method_name: str, symbol: str, value: Decimal) -> Decimal:
        method = getattr(self.exchange, method_name, None)
        if not callable(method):
            raise NotImplementedError(f"CCXT {method_name} is required for safe precision handling")
        formatted = method(symbol, format(value, "f"))
        result = _decimal(formatted, f"{method_name} result")
        if result is None or result <= 0:
            raise ValueError(f"{method_name} rounded the order value to zero or below")
        return result

    async def _market(self, symbol: str) -> Mapping[str, Any]:
        markets = await self.exchange.load_markets()
        raw = markets.get(symbol)
        if not isinstance(raw, Mapping):
            raise TypeError(f"market metadata is unavailable for {symbol}")
        market_flag = raw.get(self.market_type)
        if not isinstance(market_flag, bool):
            raise TypeError(f"{symbol} has no boolean {self.market_type} market flag")
        if not market_flag:
            raise ValueError(f"{symbol} is not a {self.market_type} market on this adapter")
        return self.market_adapter._market_record(symbol, raw)

    async def _configure_derivative(self, authorization: ExecutionAuthorization) -> None:
        if authorization.leverage is None:
            raise ValueError("a whole-number leverage setting is required for Demo derivatives")
        key = (
            authorization.instrument_id,
            authorization.position_mode,
            str(authorization.leverage),
            authorization.margin_mode,
        )
        async with self._configuration_lock:
            if key in self._configured:
                return
            set_position_mode = getattr(self.exchange, "set_position_mode", None)
            set_margin_mode = getattr(self.exchange, "set_margin_mode", None)
            set_leverage = getattr(self.exchange, "set_leverage", None)
            if not all(callable(method) for method in (set_position_mode, set_margin_mode, set_leverage)):
                raise NotImplementedError(
                    "this venue adapter must support position mode, margin mode and leverage configuration"
                )
            await set_position_mode(authorization.position_mode == "hedged", authorization.instrument_id)
            await set_margin_mode(authorization.margin_mode, authorization.instrument_id)
            await set_leverage(
                int(authorization.leverage),
                authorization.instrument_id,
                {"marginMode": authorization.margin_mode},
            )
            self._configured.add(key)

    def _order_params(self, authorization: ExecutionAuthorization) -> dict[str, Any]:
        params: dict[str, Any] = {
            "clientOrderId": authorization.proposal_id.hex,
        }
        if authorization.order_type == "limit":
            params["timeInForce"] = authorization.time_in_force
            if authorization.post_only:
                params["postOnly"] = True
        if authorization.reduce_only:
            params["reduceOnly"] = True
        if authorization.position_mode == "hedged":
            if self.exchange_id == "bybit":
                params["positionIdx"] = 1 if authorization.position_side == "LONG" else 2
            elif self.exchange_id == "okx":
                params["posSide"] = authorization.position_side.lower()
            else:
                params["positionSide"] = authorization.position_side
        return params

    async def _prepare_order(
        self,
        authorization: ExecutionAuthorization,
    ) -> tuple[Decimal, Decimal | None, dict[str, Any]]:
        self._require_auth()
        if not isinstance(authorization, ExecutionAuthorization):
            raise TypeError("a risk-issued ExecutionAuthorization is required")
        if authorization.account_mode is not AccountMode.DEMO:
            raise PermissionError("only Demo-scoped execution authorizations are accepted")

        market = await self._market(authorization.instrument_id)
        derivative = self.market_type in {"swap", "future"}
        if derivative:
            if market.get("inverse") is True or market.get("linear") is not True:
                raise ValueError("inverse or unclassified derivative contracts are not enabled in this execution adapter")
            if authorization.leverage is None:
                raise ValueError("derivative orders require explicit leverage")
            if authorization.side.value == "sell" and not authorization.reduce_only:
                raise ValueError("derivative sell orders must be explicitly reduce-only")
            if (
                authorization.side.value == "sell"
                and authorization.position_mode == "hedged"
                and authorization.position_side != "LONG"
            ):
                raise ValueError("hedged sell reductions must target the LONG position")
            contract_size = _decimal(market.get("contractSize"), "market.contractSize")
            if contract_size is None or contract_size <= 0:
                raise ValueError("linear derivative market contractSize is missing")
            await self._configure_derivative(authorization)
        else:
            if authorization.reduce_only:
                raise ValueError("reduce_only is only supported for derivative orders")
            if authorization.position_mode != "one_way" or authorization.position_side != "BOTH":
                raise ValueError("Spot orders must use one-way/BOTH position settings")
            if authorization.leverage is not None:
                raise ValueError("leverage cannot be configured on a Spot order")
            contract_size = Decimal(1)

        order_reference_price = (
            authorization.limit_price
            if authorization.order_type == "limit"
            else authorization.reference_price
        )
        if order_reference_price is None:
            raise ValueError("a risk-issued reference price is required for pre-submit validation")
        amount = self._format(
            "amount_to_precision",
            authorization.instrument_id,
            authorization.approved_quantity,
        )
        price = self._format(
            "price_to_precision",
            authorization.instrument_id,
            order_reference_price,
        )
        constraints = check_order_constraints(
            market,
            amount=amount,
            price=price,
            contract_multiplier=contract_size,
        )
        if market.get("active") is not True or not constraints.accepted:
            details = ", ".join(constraints.violations) or "market activity is unknown"
            raise ValueError(f"post-precision market constraints rejected the order: {details}")

        order_price = price if authorization.order_type == "limit" else None
        if authorization.order_type == "limit" and order_price is None:
            raise ValueError("limit order price is required")

        params = self._order_params(authorization)
        if (
            getattr(self.market_adapter, "exchange_id", None) == "bybit"
            and getattr(self.market_adapter, "market_type", None) == "spot"
            and authorization.order_type == "market"
            and authorization.side.value == "buy"
            and authorization.stop_loss_price is not None
        ):
            raise NotImplementedError(
                "Bybit Spot market entries cannot attach TP/SL; use a marketable limit IOC entry"
            )
        if authorization.side.value == "buy" and not authorization.reduce_only:
            if authorization.stop_loss_price is None:
                raise ValueError("new long exposure requires an attached stop-loss price")
            if authorization.reference_price is None:
                raise ValueError("new long exposure requires a risk-issued current market reference price")
            market_reference = self._format(
                "price_to_precision",
                authorization.instrument_id,
                authorization.reference_price,
            )
            stop_loss = self._format(
                "price_to_precision",
                authorization.instrument_id,
                authorization.stop_loss_price,
            )
            if stop_loss >= min(price, market_reference):
                raise ValueError(
                    "long stop-loss must remain below both the rounded limit price and current market reference"
                )
            feature_value = getattr(self.exchange, "feature_value", None)
            if not callable(feature_value):
                raise NotImplementedError("CCXT exchange feature metadata is required for attached stop-loss")
            is_bybit_spot = (
                getattr(self.market_adapter, "exchange_id", None) == "bybit"
                and getattr(self.market_adapter, "market_type", None) == "spot"
            )
            if is_bybit_spot:
                # CCXT exposes Bybit Spot's paired, order-attached OCO protection
                # as one capability. It does not expose the derivatives-style
                # stopLoss/takeProfit feature flags for Spot.
                attached_tpsl_support = feature_value(
                    authorization.instrument_id,
                    "createOrder",
                    "attachedStopLossTakeProfit",
                )
                if not isinstance(attached_tpsl_support, Mapping):
                    raise NotImplementedError(
                        "Bybit Spot attached TP/SL OCO is not confirmed for this market"
                    )
            else:
                stop_loss_support = feature_value(
                    authorization.instrument_id,
                    "createOrder",
                    "stopLoss",
                )
                if not stop_loss_support:
                    raise NotImplementedError(
                        "exchange does not confirm attached stop-loss support for this market"
                    )
            params["stopLoss"] = {
                "triggerPrice": format(stop_loss, "f"),
                "type": "market",
            }
            if authorization.take_profit_price is not None:
                take_profit = self._format(
                    "price_to_precision",
                    authorization.instrument_id,
                    authorization.take_profit_price,
                )
                if take_profit <= market_reference:
                    raise ValueError("take-profit trigger must be above the current market reference")
                if not is_bybit_spot:
                    take_profit_support = feature_value(
                        authorization.instrument_id,
                        "createOrder",
                        "takeProfit",
                    )
                    if not take_profit_support:
                        raise NotImplementedError(
                            "exchange does not confirm attached take-profit support for this market"
                        )
                params["takeProfit"] = {
                    "triggerPrice": format(take_profit, "f"),
                    "type": "market",
                }

        create_order = getattr(self.exchange, "create_order", None)
        if not callable(create_order):
            raise NotImplementedError("CCXT create_order is unavailable")
        return amount, order_price, params

    async def submit(self, authorization: ExecutionAuthorization) -> str:
        try:
            amount, order_price, params = await self._prepare_order(authorization)
        except Exception as error:
            raise OrderNotSubmitted(
                f"Demo order was not submitted: {type(error).__name__}"
            ) from error

        try:
            result = await self.exchange.create_order(
                authorization.instrument_id,
                authorization.order_type,
                authorization.side.value,
                format(amount, "f"),
                format(order_price, "f") if order_price is not None else None,
                params,
            )
        except Exception as error:
            definitive_names = {
                "InvalidOrder",
                "InsufficientFunds",
                "AuthenticationError",
                "PermissionDenied",
                "BadRequest",
                "BadSymbol",
            }
            if type(error).__name__ in definitive_names:
                raise DefinitiveDemoOrderRejection(
                    f"Demo venue definitively rejected the order: {type(error).__name__}"
                ) from error
            # Network errors and unclassified exchange failures remain ambiguous.
            raise

        snapshot = DemoOrderSnapshot.from_ccxt(result)
        if params.get("stopLoss") and params.get("takeProfit"):
            self._submitted_protection[snapshot.venue_order_id] = {
                "proposal_id": authorization.proposal_id.hex,
                "instrument_id": authorization.instrument_id,
                "side": authorization.side.value,
                "stop_loss_price": str(params["stopLoss"]["triggerPrice"]),
                "take_profit_price": str(params["takeProfit"]["triggerPrice"]),
                "quantity": format(amount, "f"),
            }
        return snapshot.venue_order_id

    def protection_for_order(self, venue_order_id: str) -> Mapping[str, str] | None:
        """Return the exact rounded attached protection sent with an accepted order."""
        protection = self._submitted_protection.get(venue_order_id)
        return dict(protection) if protection is not None else None

    async def submit_order(self, authorization: ExecutionAuthorization) -> str:
        """Protocol-compatible alias for the Demo-only submit method."""
        return await self.submit(authorization)

    async def cancel_order(self, venue_order_id: str, instrument_id: str) -> DemoOrderSnapshot:
        self._require_auth()
        if not venue_order_id or not instrument_id:
            raise ValueError("venue_order_id and instrument_id are required")
        result = await self.exchange.cancel_order(venue_order_id, instrument_id)
        if not isinstance(result, Mapping) or not result.get("id") or not result.get("symbol"):
            result = await self.fetch_order(venue_order_id, instrument_id)
        return DemoOrderSnapshot.from_ccxt(result)

    async def cancel_trigger_order(self, venue_order_id: str, instrument_id: str) -> DemoOrderSnapshot:
        self._require_auth()
        if (
            getattr(self.market_adapter, "exchange_id", None) != "bybit"
            or getattr(self.market_adapter, "market_type", None) != "spot"
        ):
            raise NotImplementedError("trigger-order cancellation is implemented only for Bybit Spot")
        if not venue_order_id or not instrument_id:
            raise ValueError("venue_order_id and instrument_id are required")
        last_error = None
        for order_filter in ("tpslOrder", "OcoOrder"):
            try:
                result = await self.exchange.cancel_order(
                    venue_order_id,
                    instrument_id,
                    {"orderFilter": order_filter},
                )
                break
            except Exception as error:  # noqa: BLE001 - try both supported Bybit Spot protection filters.
                last_error = error
        else:
            raise last_error
        if not isinstance(result, Mapping) or not result.get("id") or not result.get("symbol"):
            result = await self.fetch_order(venue_order_id, instrument_id)
        return DemoOrderSnapshot.from_ccxt(result)

    async def fetch_order(self, venue_order_id: str, instrument_id: str) -> DemoOrderSnapshot:
        self._require_auth()
        is_bybit_spot = (
            getattr(self.market_adapter, "exchange_id", None) == "bybit"
            and getattr(self.market_adapter, "market_type", None) == "spot"
        )
        primary_params = {"acknowledged": True} if is_bybit_spot else {}
        try:
            result = await self.exchange.fetch_order(
                venue_order_id,
                instrument_id,
                primary_params or None,
            )
        except Exception as primary_error:
            if not is_bybit_spot:
                raise
            last_error = primary_error
            for order_filter in ("tpslOrder", "OcoOrder"):
                try:
                    result = await self.exchange.fetch_order(
                        venue_order_id,
                        instrument_id,
                        {"acknowledged": True, "orderFilter": order_filter},
                    )
                    break
                except Exception as error:  # noqa: BLE001 - try the next supported Bybit Spot order filter.
                    last_error = error
            else:
                raise last_error
        return DemoOrderSnapshot.from_ccxt(result)

    def _normalize_trade_rows(
        self, rows, instrument_id: str | None
    ) -> tuple[Mapping[str, Any], ...]:
        normalized: list[Mapping[str, Any]] = []
        for trade in rows:
            if not isinstance(trade, Mapping) or not trade.get("id"):
                raise ValueError("CCXT trade report is missing its unique trade id")
            fee = trade.get("fee") or {}
            if not isinstance(fee, Mapping):
                raise TypeError("CCXT trade fee report must be a mapping")
            normalized.append({
                "id": str(trade["id"]),
                "order": str(trade.get("order") or ""),
                "symbol": str(trade.get("symbol") or instrument_id),
                "side": str(trade.get("side") or "").lower(),
                "amount": str(_decimal(trade.get("amount"), "trade.amount")),
                "price": str(_decimal(trade.get("price"), "trade.price")),
                "cost": str(_decimal(trade.get("cost"), "trade.cost", optional=True))
                if trade.get("cost") is not None else None,
                "fee": str(_decimal(fee.get("cost", 0), "trade.fee")),
                "timestamp": trade.get("timestamp"),
            })
        return tuple(normalized)

    async def fetch_order_trades(
        self,
        venue_order_id: str,
        instrument_id: str,
        *,
        limit: int = 1000,
    ) -> tuple[Mapping[str, Any], ...]:
        """Fetch fills scoped to one order when the exchange exposes that endpoint."""
        self._require_auth()
        if not venue_order_id or not instrument_id:
            raise ValueError("venue_order_id and instrument_id are required")
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        capabilities = getattr(self.exchange, "has", None)
        method = getattr(self.exchange, "fetch_order_trades", None)
        if not isinstance(capabilities, Mapping) or capabilities.get("fetchOrderTrades") is not True or not callable(method):
            raise NotImplementedError("exchange does not expose order-scoped trade history")
        rows = await method(venue_order_id, instrument_id, None, limit)
        return self._normalize_trade_rows(rows, instrument_id)

    async def fetch_my_trades(
        self,
        instrument_id: str | None,
        *,
        since: int | None = None,
        limit: int = 100,
    ) -> tuple[Mapping[str, Any], ...]:
        self._require_auth()
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        rows = await self.exchange.fetch_my_trades(instrument_id, since, limit)
        return self._normalize_trade_rows(rows, instrument_id)

    async def reconcile(self) -> Mapping[str, Any]:
        """Fetch current venue state; full historical coverage is intentionally not assumed."""
        self._require_auth()
        open_orders = await self.market_adapter.fetch_open_orders()
        balances = await self.market_adapter.fetch_balances()
        recent_fills = await self.fetch_my_trades(None, limit=1000)
        positions = await self.market_adapter.fetch_positions()
        return {
            "complete": False,
            "history_complete": False,
            "scope": "balances_open_orders_recent_fills_and_current_positions",
            "balances": {currency: str(amount) for currency, amount in balances.items()},
            "open_orders": tuple(DemoOrderSnapshot.from_ccxt(row) for row in open_orders),
            "recent_fills": recent_fills,
            "positions": positions,
            "reason": "bounded recent fills and current positions do not prove complete historical execution coverage",
        }

    async def close(self) -> None:
        await self.market_adapter.close()
