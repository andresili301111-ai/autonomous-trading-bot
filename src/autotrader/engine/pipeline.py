"""End-to-end proposal -> risk -> Demo execution orchestration."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from autotrader.engine.event_bus import EventBus
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.ports import EventStorePort, StrategyPort
from autotrader.engine.risk_gate import IndependentRiskGate
from autotrader.engine.signals import ExecutionAuthorization
from autotrader.execution.coordinator import ExecutionCoordinator


@dataclass(frozen=True, slots=True)
class PipelineOutcome:
    proposal_id: UUID
    approved: bool
    reason: str
    approved_quantity: Decimal | None = None
    venue_order_id: str | None = None


class ReconciliationRequiredError(RuntimeError):
    """The venue may have accepted an order; do not submit more until reconciled."""

    def __init__(self, message: str, *, proposal_id: UUID | None = None,
                 venue_order_id: str | None = None) -> None:
        super().__init__(message)
        self.proposal_id = proposal_id
        self.venue_order_id = venue_order_id


class TradingPipeline:
    """Coordinates strategy, mandatory risk gate, execution and durable events."""

    def __init__(self, *, strategy: StrategyPort, risk_gate: IndependentRiskGate,
                 execution: ExecutionCoordinator, events: EventBus,
                 event_store: EventStorePort | None = None) -> None:
        self._strategy = strategy
        self._risk_gate = risk_gate
        self._execution = execution
        self._events = events
        self._event_store = event_store
        self._reconciliation_required = False
        self._reconciliation_proposal_id: UUID | None = None
        self._reconciliation_venue_order_id: str | None = None

    def confirm_reconciled(self) -> None:
        """Release the trading hold only after venue/local state is reconciled.

        The caller is responsible for fetching venue state, resolving unknown
        orders, persisting the resulting orders/fills/positions, and verifying
        that no unresolved execution remains before calling this method.
        """
        self._reconciliation_required = False
        self._reconciliation_proposal_id = None
        self._reconciliation_venue_order_id = None

    async def _publish(self, event: EventEnvelope) -> None:
        # Persist before exposing the event or proceeding to a subsequent side effect.
        if self._event_store is not None:
            self._event_store.append(event)
        await self._events.publish(event)

    async def process_snapshot(self, market_snapshot: Mapping[str, object],
                               risk_snapshot: Mapping[str, object]) -> Sequence[PipelineOutcome]:
        if self._reconciliation_required:
            raise ReconciliationRequiredError(
                "trading is halted until venue state reconciliation is confirmed",
                proposal_id=self._reconciliation_proposal_id,
                venue_order_id=self._reconciliation_venue_order_id,
            )
        proposals = await self._strategy.propose(market_snapshot)
        outcomes: list[PipelineOutcome] = []
        # A single account snapshot cannot safely authorize multiple successful
        # submissions: the venue state may change after the first order.
        snapshot_consumed = False
        for proposal in proposals:
            await self._publish(EventEnvelope(
                EventType.SIGNAL_PROPOSED, "strategy",
                {"proposal_id": str(proposal.proposal_id), "instrument_id": proposal.instrument_id,
                 "side": proposal.side.value, "quantity": str(proposal.proposed_quantity),
                 "model_id": proposal.model_id}, instrument_id=proposal.instrument_id,
            ))
            if snapshot_consumed:
                reason = "fresh account risk snapshot required after the previous submission"
                await self._publish(EventEnvelope(
                    EventType.RISK_REJECTED, "risk",
                    {"proposal_id": str(proposal.proposal_id), "reason": reason},
                    causation_id=proposal.proposal_id, instrument_id=proposal.instrument_id,
                ))
                outcomes.append(PipelineOutcome(proposal.proposal_id, False, reason))
                continue

            decision = self._risk_gate.authorize(proposal, risk_snapshot)
            if not decision.approved or decision.authorization is None:
                await self._publish(EventEnvelope(
                    EventType.RISK_REJECTED, "risk",
                    {"proposal_id": str(proposal.proposal_id), "reason": decision.reason},
                    causation_id=proposal.proposal_id, instrument_id=proposal.instrument_id,
                ))
                outcomes.append(PipelineOutcome(proposal.proposal_id, False, decision.reason))
                continue

            authorization: ExecutionAuthorization = decision.authorization
            await self._publish(EventEnvelope(
                EventType.RISK_APPROVED, "risk",
                {"proposal_id": str(proposal.proposal_id),
                 "authorization_id": str(authorization.authorization_id),
                 "approved_quantity": str(authorization.approved_quantity)},
                causation_id=proposal.proposal_id, instrument_id=proposal.instrument_id,
            ))
            try:
                venue_order_id = await self._execution.submit(authorization)
                snapshot_consumed = True
            except Exception as error:
                self._reconciliation_required = True
                self._reconciliation_proposal_id = proposal.proposal_id
                try:
                    await self._publish(EventEnvelope(
                        EventType.ORDER_UNKNOWN, "execution",
                        {"proposal_id": str(proposal.proposal_id),
                         "error_type": type(error).__name__, "reconciliation_required": True},
                        causation_id=authorization.authorization_id,
                        instrument_id=proposal.instrument_id,
                    ))
                except Exception as persistence_error:
                    raise ReconciliationRequiredError(
                        "execution outcome is unknown and the unknown-order event could not be recorded; "
                        "reconcile venue state before any further submission",
                        proposal_id=proposal.proposal_id,
                    ) from persistence_error
                raise ReconciliationRequiredError(
                    "execution outcome is unknown; reconcile venue state before any further submission",
                    proposal_id=proposal.proposal_id,
                ) from error
            try:
                await self._publish(EventEnvelope(
                    EventType.ORDER_ACKNOWLEDGED, "execution",
                    {"proposal_id": str(proposal.proposal_id), "venue_order_id": venue_order_id},
                    causation_id=authorization.authorization_id,
                    instrument_id=proposal.instrument_id,
                ))
            except Exception as error:
                self._reconciliation_required = True
                self._reconciliation_proposal_id = proposal.proposal_id
                self._reconciliation_venue_order_id = venue_order_id
                raise ReconciliationRequiredError(
                    "order was submitted but acknowledgement was not fully published; "
                    "reconcile venue state before any further submission",
                    proposal_id=proposal.proposal_id,
                    venue_order_id=venue_order_id,
                ) from error
            outcomes.append(PipelineOutcome(proposal.proposal_id, True, decision.reason,
                                            authorization.approved_quantity, venue_order_id))
        return tuple(outcomes)
