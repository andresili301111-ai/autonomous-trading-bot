"""Persist Demo order state and deduplicated fills across process restarts."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.signals import AccountMode, ExecutionAuthorization
from autotrader.execution.coordinator import ExecutionCoordinator
from autotrader.execution.errors import DefinitiveDemoOrderRejection, ExecutionRejected
from autotrader.persistence.models import FillRecord, OrderRecord, PositionRecord
from autotrader.persistence.store import SqlAlchemyEventStore


DUST = Decimal("0.00000001")


def _decimal(value: object, field: str) -> Decimal:
    if isinstance(value, bool):
        raise TypeError(f"{field} must be a decimal value")
    result = value if isinstance(value, Decimal) else Decimal(str(value))
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


class DemoOrderLifecycle:
    """Coordinates Demo execution with durable order, fill and position records."""

    account_mode = AccountMode.DEMO

    def __init__(
        self,
        execution: ExecutionCoordinator,
        store: SqlAlchemyEventStore,
        *,
        venue: str,
        account_id: str,
    ) -> None:
        if not venue or not account_id:
            raise ValueError("venue and account_id are required")
        self._execution = execution
        self._store = store
        self._venue = venue
        self._account_id = account_id

    def _find_order(self, venue_order_id: str) -> OrderRecord | None:
        return self._store.find_order(
            venue=self._venue,
            venue_order_id=venue_order_id,
        )

    def _persist_authorized_order(
        self,
        authorization: ExecutionAuthorization,
        venue_order_id: str,
    ) -> OrderRecord:
        client_order_id = authorization.proposal_id.hex
        existing = self._store.find_order(
            venue=self._venue,
            client_order_id=client_order_id,
        )
        record = OrderRecord(
            id=existing.id if existing is not None else str(uuid4()),
            venue=self._venue,
            venue_order_id=venue_order_id,
            client_order_id=client_order_id,
            instrument_id=authorization.instrument_id,
            side=authorization.side.value,
            order_type=authorization.order_type,
            status="open",
            quantity=authorization.approved_quantity,
            filled_quantity=Decimal(0),
            average_price=None,
            updated_at=datetime.now(timezone.utc),
        )
        return self._store.upsert_order(record)

    def _persist_order_snapshot(self, snapshot, *, fallback_client_id: str | None = None) -> OrderRecord:
        if not snapshot.side or not snapshot.order_type:
            raise ValueError("venue order snapshot requires side and order type")
        existing = self._find_order(snapshot.venue_order_id)
        existing_client_id = existing.client_order_id if existing is not None else None
        client_order_id = (
            existing_client_id
            if existing_client_id and existing_client_id.startswith("protection:")
            else fallback_client_id
            or existing_client_id
            or snapshot.client_order_id
            or f"external:{snapshot.venue_order_id}"
        )
        # UUID shape is not proof of bot ownership. A discovered order is
        # engine-owned only when its venue ID and client ID match a durable ack.
        if not client_order_id.startswith("protection:") and fallback_client_id is None:
            candidate_client_id = snapshot.client_order_id or existing_client_id
            matched_proposal_id = None
            acknowledged = self._store.read_after(
                limit=10_000,
                event_type=EventType.ORDER_ACKNOWLEDGED.value,
            )
            if len(acknowledged) < 10_000 and candidate_client_id:
                try:
                    venue_client_id = UUID(str(candidate_client_id)).hex
                except (ValueError, TypeError, AttributeError):
                    venue_client_id = None
                if venue_client_id is not None:
                    for event in acknowledged:
                        payload = event.payload or {}
                        try:
                            proposal_id = UUID(str(payload.get("proposal_id"))).hex
                            venue_id = str(payload.get("venue_order_id") or "")
                        except (ValueError, TypeError, AttributeError):
                            continue
                        if venue_id != snapshot.venue_order_id or proposal_id != venue_client_id:
                            continue
                        existing_proposal = self._store.find_order(
                            venue=self._venue,
                            client_order_id=proposal_id,
                        )
                        # Do not collide with a durable pre-submit intent row.
                        if existing_proposal is None or existing_proposal.id == (existing.id if existing else None):
                            matched_proposal_id = proposal_id
                        break
            client_order_id = matched_proposal_id or f"external:{snapshot.venue_order_id}"
        status = snapshot.status
        quantity = snapshot.amount
        filled_quantity = snapshot.filled
        average_price = snapshot.average_price
        if existing is not None and existing.status == "external_fills_only":
            terminal_statuses = {"closed", "canceled", "rejected", "expired"}
            if fallback_client_id is None and snapshot.status not in terminal_statuses:
                status = "external_fills_only"
            quantity = max(existing.quantity, quantity)
            filled_quantity = max(existing.filled_quantity, filled_quantity)
            if existing.average_price is not None and existing.filled_quantity >= snapshot.filled:
                average_price = existing.average_price
        record = OrderRecord(
            id=existing.id if existing is not None else str(uuid4()),
            venue=self._venue,
            venue_order_id=snapshot.venue_order_id,
            client_order_id=client_order_id,
            instrument_id=snapshot.symbol,
            side=snapshot.side,
            order_type=snapshot.order_type,
            status=status,
            quantity=quantity,
            filled_quantity=filled_quantity,
            average_price=average_price,
            updated_at=datetime.now(timezone.utc),
        )
        return self._store.upsert_order(record)

    def _protection_client_id(self, snapshot, balances) -> str | None:
        """Link a Bybit Spot TP/SL child only to the unique parent explaining current inventory."""
        if (
            self._venue != "bybit"
            or getattr(snapshot, "order_filter", None) not in {"tpslorder", "ocoorder"}
            or str(getattr(snapshot, "side", "")).lower() != "sell"
            or not isinstance(balances, Mapping)
            or (
                getattr(snapshot, "trigger_price", None) is None
                and not (
                    getattr(snapshot, "stop_loss_price", None) is not None
                    and getattr(snapshot, "take_profit_price", None) is not None
                )
            )
        ):
            return None

        base = str(snapshot.symbol).split("/", 1)[0]
        current_balance = _decimal(balances.get(base, 0), f"balance.{base}")
        requests = self._store.read_after(
            limit=10_000,
            event_type=EventType.ORDER_PROTECTION_REQUESTED.value,
        )
        if len(requests) >= 10_000:
            return None

        matches: list[tuple[str, str, str]] = []
        trigger = snapshot.trigger_price
        local_orders = self._store.list_orders(venue=self._venue, limit=10_000)
        for event in requests:
            payload = event.payload or {}
            if event.venue != self._venue or event.instrument_id != snapshot.symbol:
                continue
            if payload.get("side") != "buy":
                continue
            proposal_id = payload.get("proposal_id")
            parent_order_id = str(payload.get("parent_order_id") or "")
            if not isinstance(proposal_id, str) or len(proposal_id) != 32 or not parent_order_id:
                continue
            parent = self._find_order(parent_order_id)
            if parent is None or parent.side != "buy":
                continue

            parent_fills = self._store.list_fills_for_order(
                venue=self._venue,
                order_id=parent.id,
            )
            net_quantity = sum(
                (fill.quantity if parent.side == "buy" else -fill.quantity for fill in parent_fills),
                start=Decimal(0),
            )
            for child in local_orders:
                if not child.client_order_id.startswith(f"protection:{proposal_id}:"):
                    continue
                child_fills = self._store.list_fills_for_order(
                    venue=self._venue,
                    order_id=child.id,
                )
                net_quantity += sum(
                    (fill.quantity if child.side == "buy" else -fill.quantity for fill in child_fills),
                    start=Decimal(0),
                )

            # A newly observed filled child is initially stored as external.
            # Include its fills while proving which parent protection request it belongs to.
            pending_child = self._find_order(snapshot.venue_order_id)
            if (
                pending_child is not None
                and pending_child.client_order_id.startswith("external:")
                and pending_child.side == "sell"
            ):
                pending_fills = self._store.list_fills_for_order(
                    venue=self._venue,
                    order_id=pending_child.id,
                )
                net_quantity -= sum(
                    (fill.quantity for fill in pending_fills),
                    start=Decimal(0),
                )

            if abs(net_quantity - current_balance) > max(DUST, abs(net_quantity) * Decimal("0.002")):
                continue
            if (
                snapshot.order_filter == "ocoorder"
                and snapshot.stop_loss_price is not None
                and snapshot.take_profit_price is not None
                and _decimal(payload.get("stop_loss_price"), "stop_loss_price")
                == snapshot.stop_loss_price
                and _decimal(payload.get("take_profit_price"), "take_profit_price")
                == snapshot.take_profit_price
            ):
                matches.append((proposal_id, "oco", parent_order_id))
                continue
            if trigger is not None:
                for role in ("stop_loss", "take_profit"):
                    raw_price = payload.get(f"{role}_price")
                    if raw_price is not None and _decimal(raw_price, f"{role}_price") == trigger:
                        matches.append((proposal_id, role, parent_order_id))

        if len(matches) != 1:
            return None

        proposal_id, role, parent_order_id = matches[0]
        client_order_id = f"protection:{proposal_id}:{role}"
        discovered = self._store.read_after(
            limit=10_000,
            event_type=EventType.ORDER_PROTECTION_DISCOVERED.value,
        )
        for event in discovered:
            payload = event.payload or {}
            if (
                payload.get("proposal_id") == proposal_id
                and payload.get("role") == role
                and payload.get("venue_order_id") != snapshot.venue_order_id
            ):
                return None
        already_recorded = any(
            (event.payload or {}).get("venue_order_id") == snapshot.venue_order_id
            for event in discovered
        )
        if not already_recorded:
            self._store.append(EventEnvelope(
                EventType.ORDER_PROTECTION_DISCOVERED,
                "execution",
                {
                    "proposal_id": proposal_id,
                    "parent_order_id": parent_order_id,
                    "venue_order_id": snapshot.venue_order_id,
                    "role": role,
                    "trigger_price": str(trigger) if trigger is not None else None,
                    "stop_loss_price": str(snapshot.stop_loss_price) if snapshot.stop_loss_price is not None else None,
                    "take_profit_price": str(snapshot.take_profit_price) if snapshot.take_profit_price is not None else None,
                },
                venue=self._venue,
                instrument_id=snapshot.symbol,
            ))
        return client_order_id

    def _persist_fills(self, trades, *, venue_order_id: str, local_order: OrderRecord) -> int:
        persisted = 0
        for trade in trades:
            if str(trade.get("order") or "") != venue_order_id:
                continue
            trade_id = str(trade["id"])
            timestamp = trade.get("timestamp")
            if not isinstance(timestamp, int) or isinstance(timestamp, bool):
                raise TypeError("trade timestamp must be an integer millisecond value")
            occurred_at = datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc)
            fee = _decimal(trade.get("fee") or "0", "trade.fee")
            quantity = _decimal(trade["amount"], "trade.amount")
            price = _decimal(trade["price"], "trade.price")
            if quantity <= 0 or price <= 0:
                raise ValueError("trade amount and price must be greater than zero")
            symbol = trade.get("symbol")
            if not isinstance(symbol, str) or not symbol:
                raise ValueError("trade symbol is required")
            record = FillRecord(
                id=str(uuid4()),
                venue=self._venue,
                venue_fill_id=trade_id,
                order_id=local_order.id,
                instrument_id=symbol,
                quantity=quantity,
                price=price,
                fee=fee,
                occurred_at=occurred_at,
            )
            persisted += int(self._store.record_fill(record))
        return persisted

    def _refresh_known_order_fill_totals(self, order: OrderRecord) -> OrderRecord:
        """Bring a known order's fill aggregate forward without regressing venue state."""
        order_fills = self._store.list_fills_for_order(
            venue=self._venue,
            order_id=order.id,
        )
        if not order_fills:
            return order

        recorded_quantity = sum(
            (fill.quantity for fill in order_fills),
            start=Decimal(0),
        )
        recorded_cost = sum(
            (fill.quantity * fill.price for fill in order_fills),
            start=Decimal(0),
        )
        filled_quantity = max(order.filled_quantity, recorded_quantity)
        average_price = order.average_price
        # Only recompute VWAP when the persisted fill set covers at least the
        # venue-reported cumulative quantity; otherwise its missing older fills
        # would make the average misleading.
        if recorded_quantity >= order.filled_quantity and recorded_quantity > 0:
            average_price = recorded_cost / recorded_quantity

        status = order.status
        if filled_quantity >= order.quantity:
            status = "closed"
        elif filled_quantity > 0 and status == "open":
            status = "partially_filled"

        refreshed = OrderRecord(
            id=order.id,
            venue=order.venue,
            venue_order_id=order.venue_order_id,
            client_order_id=order.client_order_id,
            instrument_id=order.instrument_id,
            side=order.side,
            order_type=order.order_type,
            status=status,
            quantity=order.quantity,
            filled_quantity=filled_quantity,
            average_price=average_price,
            updated_at=datetime.now(timezone.utc),
        )
        self._store.upsert_order(refreshed)
        return refreshed

    def _persist_reconciliation_fills(self, trades) -> int:
        groups: dict[str, list[dict]] = {}
        for trade in trades:
            raw_order_id = str(trade.get("order") or "")
            group_id = raw_order_id or f"external-fill:{trade['id']}"
            groups.setdefault(group_id, []).append(dict(trade))

        persisted = 0
        for group_id, group in groups.items():
            normalized_group = []
            for trade in group:
                quantity = _decimal(trade["amount"], "trade.amount")
                price = _decimal(trade["price"], "trade.price")
                if quantity <= 0 or price <= 0:
                    raise ValueError("reconciliation trade amount and price must be greater than zero")
                normalized_group.append((trade, quantity, price))
            total_quantity = sum(
                (quantity for _, quantity, _ in normalized_group),
                start=Decimal(0),
            )
            total_cost = sum(
                (quantity * price for _, quantity, price in normalized_group),
                start=Decimal(0),
            )
            if total_quantity <= 0:
                raise ValueError("reconciliation fill group must have positive quantity")
            first = group[0]
            existing = self._find_order(group_id)
            if existing is not None and not existing.client_order_id.startswith("external:"):
                persisted += self._persist_fills(
                    group,
                    venue_order_id=group_id,
                    local_order=existing,
                )
                self._refresh_known_order_fill_totals(existing)
                continue

            local_order = existing
            if local_order is None:
                local_order = self._store.upsert_order(OrderRecord(
                    id=str(uuid4()),
                    venue=self._venue,
                    venue_order_id=group_id,
                    client_order_id=f"external:{group_id}",
                    instrument_id=str(first["symbol"]),
                    side=str(first["side"]),
                    order_type="market",
                    status="external_fills_only",
                    quantity=total_quantity,
                    filled_quantity=total_quantity,
                    average_price=total_cost / total_quantity,
                    updated_at=datetime.now(timezone.utc),
                ))
            for trade in group:
                trade["order"] = group_id
            persisted += self._persist_fills(
                group,
                venue_order_id=group_id,
                local_order=local_order,
            )

            order_fills = self._store.list_fills_for_order(
                venue=self._venue,
                order_id=local_order.id,
            )
            cumulative_quantity = sum(
                (fill.quantity for fill in order_fills),
                start=Decimal(0),
            )
            cumulative_cost = sum(
                (fill.quantity * fill.price for fill in order_fills),
                start=Decimal(0),
            )
            if cumulative_quantity > 0:
                self._store.upsert_order(OrderRecord(
                    id=local_order.id,
                    venue=self._venue,
                    venue_order_id=group_id,
                    client_order_id=local_order.client_order_id,
                    instrument_id=local_order.instrument_id,
                    side=local_order.side,
                    order_type=local_order.order_type,
                    status="external_fills_only",
                    quantity=cumulative_quantity,
                    filled_quantity=cumulative_quantity,
                    average_price=cumulative_cost / cumulative_quantity,
                    updated_at=datetime.now(timezone.utc),
                ))
        return persisted

    async def submit(self, authorization: ExecutionAuthorization) -> str:
        """Submit once, then durably record the accepted venue order."""
        # Coordinator reservations are process-local. A restarted process must
        # consult durable state before it can submit the same proposal again.
        existing = self._store.find_order(
            venue=self._venue,
            client_order_id=authorization.proposal_id.hex,
        )
        if existing is not None:
            raise ValueError(
                "proposal already has a persisted venue order; reconcile it instead of resubmitting"
            )
        # Persist an intent before crossing the network boundary. If the
        # venue accepts the order but the response is lost (or the process
        # crashes), the durable row prevents a restart from submitting the
        # same proposal again. Reconciliation can later attach the venue ID.
        intent = OrderRecord(
            id=str(uuid4()),
            venue=self._venue,
            venue_order_id=None,
            client_order_id=authorization.proposal_id.hex,
            instrument_id=authorization.instrument_id,
            side=authorization.side.value,
            order_type=authorization.order_type,
            status="submitting",
            quantity=authorization.approved_quantity,
            filled_quantity=Decimal(0),
            average_price=None,
            updated_at=datetime.now(timezone.utc),
        )
        self._store.upsert_order(intent)
        try:
            venue_order_id = await self._execution.submit(authorization)
        except ExecutionRejected as error:
            # These typed outcomes guarantee that no venue order was accepted.
            # Persist the terminal result instead of leaving a misleading
            # "submitting" intent behind. Ambiguous network/time-out failures
            # deliberately remain "submitting" and continue to block retries.
            status = (
                "rejected"
                if isinstance(error, DefinitiveDemoOrderRejection)
                else "not_submitted"
            )
            self._store.upsert_order(OrderRecord(
                id=intent.id,
                venue=intent.venue,
                venue_order_id=None,
                client_order_id=intent.client_order_id,
                instrument_id=intent.instrument_id,
                side=intent.side,
                order_type=intent.order_type,
                status=status,
                quantity=intent.quantity,
                filled_quantity=Decimal(0),
                average_price=None,
                updated_at=datetime.now(timezone.utc),
            ))
            self._execution.release_definitive_rejection(authorization.proposal_id)
            raise
        self._persist_authorized_order(authorization, venue_order_id)
        protection = self._execution.protection_for_order(venue_order_id)
        if protection is not None:
            self._store.append(EventEnvelope(
                EventType.ORDER_PROTECTION_REQUESTED,
                "execution",
                {
                    **dict(protection),
                    "parent_order_id": venue_order_id,
                },
                venue=self._venue,
                instrument_id=authorization.instrument_id,
            ))
        return venue_order_id

    async def refresh_order(self, venue_order_id: str, instrument_id: str):
        """Refresh status and persist every newly observed fill exactly once."""
        snapshot = await self._execution.fetch_order(venue_order_id, instrument_id)
        local_order = self._persist_order_snapshot(snapshot)
        try:
            trades = await self._execution.fetch_order_trades(
                venue_order_id, instrument_id, limit=1000
            )
        except NotImplementedError:
            # Fallback for venues without an order-scoped endpoint. This is
            # bounded recent history and cannot guarantee old fills are found.
            trades = await self._execution.fetch_my_trades(instrument_id, limit=1000)
        self._persist_fills(trades, venue_order_id=venue_order_id, local_order=local_order)
        refreshed_order = self._refresh_known_order_fill_totals(local_order)
        if refreshed_order is not local_order:
            return replace(
                snapshot,
                status=refreshed_order.status,
                filled=refreshed_order.filled_quantity,
                remaining=max(Decimal(0), refreshed_order.quantity - refreshed_order.filled_quantity),
                average_price=refreshed_order.average_price,
                cost=(
                    refreshed_order.average_price * refreshed_order.filled_quantity
                    if refreshed_order.average_price is not None
                    else snapshot.cost
                ),
            )
        return snapshot

    async def fetch_order(self, venue_order_id: str, instrument_id: str):
        """Protocol-compatible order query which also persists fills."""
        return await self.refresh_order(venue_order_id, instrument_id)

    async def fetch_my_trades(
        self,
        instrument_id: str | None,
        *,
        since: int | None = None,
        limit: int = 100,
    ):
        return await self._execution.fetch_my_trades(instrument_id, since=since, limit=limit)

    def release_definitive_rejection(self, proposal_id) -> None:
        self._execution.release_definitive_rejection(proposal_id)

    async def cancel_order(self, venue_order_id: str, instrument_id: str):
        """Cancel an open order, then query final state to preserve any partial fills."""
        await self._execution.cancel_order(venue_order_id, instrument_id)
        return await self.refresh_order(venue_order_id, instrument_id)

    async def cancel_trigger_order(self, venue_order_id: str, instrument_id: str):
        """Cancel a Bybit Spot TP/SL OCO order and persist its final state and fills."""
        await self._execution.cancel_trigger_order(venue_order_id, instrument_id)
        return await self.refresh_order(venue_order_id, instrument_id)

    async def reconcile(self):
        """Persist the current venue snapshot without claiming incomplete history is complete."""
        report = await self._execution.reconcile()
        balances = report.get("balances")
        if isinstance(balances, Mapping):
            self._store.append(EventEnvelope(
                EventType.ACCOUNT_BALANCE_SNAPSHOT,
                "demo-reconciliation",
                {
                    "venue": self._venue,
                    "account_id": self._account_id,
                    "balances": dict(balances),
                    "scope": report.get("scope", "unknown"),
                },
            ))
        recent_fills = tuple(report.get("recent_fills", ()))
        known_fills = tuple(
            trade
            for trade in recent_fills
            if trade.get("order")
            and (known := self._find_order(str(trade["order"]))) is not None
            and not known.client_order_id.startswith("external:")
        )
        self._persist_reconciliation_fills(known_fills)

        # First persist unknown fills as external. If they belong to an attached
        # TP/SL child, the order lookup below can then prove the exact child ID
        # against the now-updated parent/position balance and reclassify it.
        unknown_fills = tuple(
            trade
            for trade in recent_fills
            if not trade.get("order")
            or (
                (known := self._find_order(str(trade["order"]))) is None
                or known.client_order_id.startswith("external:")
            )
        )
        self._persist_reconciliation_fills(unknown_fills)

        balances = report.get("balances")
        for trade in unknown_fills:
            order_id = str(trade.get("order") or "")
            symbol = str(trade.get("symbol") or "")
            if not order_id or not symbol:
                continue
            try:
                child_snapshot = await self._execution.fetch_order(order_id, symbol)
            except Exception:  # noqa: BLE001, S112 - unresolved fills remain external and block recovery.
                continue
            self._persist_order_snapshot(
                child_snapshot,
                fallback_client_id=self._protection_client_id(child_snapshot, balances),
            )

        for snapshot in report.get("open_orders", ()):
            self._persist_order_snapshot(
                snapshot,
                fallback_client_id=self._protection_client_id(snapshot, balances),
            )
        for position in report.get("positions", ()):
            if not isinstance(position, dict):
                raise TypeError("venue position report must be a mapping")
            symbol = position.get("symbol")
            side = str(position.get("side") or "").lower()
            raw_quantity = position.get("contracts")
            if not symbol or raw_quantity is None:
                continue
            quantity = _decimal(raw_quantity, "position.contracts")
            if quantity < 0:
                raise ValueError("position contracts must not be negative")
            if quantity == 0:
                if side in {"long", "short"}:
                    self._store.delete_position(
                        venue=self._venue,
                        account_id=self._account_id,
                        instrument_id=str(symbol),
                        side=side,
                    )
                continue
            if side not in {"long", "short"}:
                raise ValueError("active position report requires long/short side")
            entry_price = _decimal(position.get("entryPrice"), "position.entryPrice")
            mark_price = _decimal(position.get("markPrice"), "position.markPrice")
            leverage = _decimal(position.get("leverage"), "position.leverage")
            self._store.upsert_position(PositionRecord(
                id=str(uuid4()),
                venue=self._venue,
                account_id=self._account_id,
                instrument_id=str(symbol),
                market_type=str(position.get("type") or "swap"),
                side=side,
                quantity=quantity,
                entry_price=entry_price,
                mark_price=mark_price,
                leverage=leverage,
                updated_at=datetime.now(timezone.utc),
            ))
        return report
