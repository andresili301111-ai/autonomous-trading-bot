"""End-to-end proposal -> risk -> Demo execution orchestration."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from autotrader.engine.event_bus import EventBus
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.ports import DemoExecutionPort, EventStorePort, StrategyPort
from autotrader.engine.risk_gate import IndependentRiskGate
from autotrader.engine.signals import ExecutionAuthorization
from autotrader.execution.errors import ExecutionRejected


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
                 execution: DemoExecutionPort, events: EventBus,
                 event_store: EventStorePort | None = None,
                 require_startup_reconciliation: bool = True) -> None:
        self._strategy = strategy
        self._risk_gate = risk_gate
        self._execution = execution
        self._events = events
        self._event_store = event_store
        if not isinstance(require_startup_reconciliation, bool):
            raise TypeError("require_startup_reconciliation must be a boolean")
        self._reconciliation_required = require_startup_reconciliation
        self._reconciliation_proposal_id: UUID | None = None
        self._reconciliation_venue_order_id: str | None = None

    def _confirm_reconciled(self, report: Mapping[str, object]) -> None:
        """Release the hold only for an explicitly complete reconciliation report."""
        if report.get("complete") is not True or report.get("history_complete") is not True:
            raise PermissionError("incomplete venue history cannot release the trading hold")
        self._reconciliation_required = False
        self._reconciliation_proposal_id = None
        self._reconciliation_venue_order_id = None

    async def cancel_order(self, venue_order_id: str, instrument_id: str):
        """Cancel an order and hold trading if the venue outcome is ambiguous."""
        if self._reconciliation_required:
            raise ReconciliationRequiredError(
                "cannot cancel through the pipeline while reconciliation is required"
            )
        try:
            result = await self._execution.cancel_order(venue_order_id, instrument_id)
        except asyncio.CancelledError:
            self._reconciliation_required = True
            self._reconciliation_proposal_id = None
            self._reconciliation_venue_order_id = venue_order_id
            try:
                await self._publish(EventEnvelope(
                    EventType.ORDER_CANCEL_UNKNOWN,
                    "execution",
                    {
                        "venue_order_id": venue_order_id,
                        "instrument_id": instrument_id,
                        "error_type": "CancelledError",
                        "reconciliation_required": True,
                    },
                    instrument_id=instrument_id,
                ))
            except Exception as persist_error:
                raise ReconciliationRequiredError(
                    "cancel was interrupted and its unknown outcome could not be persisted"
                ) from persist_error
            raise
        except Exception as error:
            self._reconciliation_required = True
            self._reconciliation_proposal_id = None
            self._reconciliation_venue_order_id = venue_order_id
            try:
                await self._publish(EventEnvelope(
                    EventType.ORDER_CANCEL_UNKNOWN,
                    "execution",
                    {
                        "venue_order_id": venue_order_id,
                        "instrument_id": instrument_id,
                        "error_type": type(error).__name__,
                        "reconciliation_required": True,
                    },
                    instrument_id=instrument_id,
                ))
            except Exception as persist_error:
                raise ReconciliationRequiredError(
                    "cancel outcome is unknown and the failure event could not be persisted"
                ) from persist_error
            raise ReconciliationRequiredError(
                "cancel outcome is unknown; trading remains halted"
            ) from error

        status = getattr(result, "status", "unknown")
        if status not in {"canceled", "cancelled", "closed", "expired", "rejected"}:
            self._reconciliation_required = True
            self._reconciliation_venue_order_id = venue_order_id
            await self._publish(EventEnvelope(
                EventType.ORDER_CANCEL_UNKNOWN,
                "execution",
                {
                    "venue_order_id": venue_order_id,
                    "instrument_id": instrument_id,
                    "status": status,
                    "reconciliation_required": True,
                },
                instrument_id=instrument_id,
            ))
            raise ReconciliationRequiredError(
                "venue has not confirmed a terminal cancel state; trading remains halted"
            )

        try:
            await self._publish(EventEnvelope(
                EventType.ORDER_CANCELLED,
                "execution",
                {
                    "venue_order_id": venue_order_id,
                    "instrument_id": instrument_id,
                    "status": status,
                    "filled": getattr(result, "filled", None),
                    "remaining": getattr(result, "remaining", None),
                },
                instrument_id=instrument_id,
            ))
        except Exception as error:
            self._reconciliation_required = True
            self._reconciliation_venue_order_id = venue_order_id
            raise ReconciliationRequiredError(
                "cancel response was received but could not be durably recorded; trading remains halted"
            ) from error
        return result

    async def reconcile(self) -> Mapping[str, object]:
        """Fetch venue state and release the trading hold only on complete coverage."""
        self._reconciliation_required = True
        await self._publish(EventEnvelope(
            EventType.RECONCILIATION_STARTED,
            "execution",
            {"reconciliation_required": self._reconciliation_required},
        ))
        try:
            report = await self._execution.reconcile()
        except Exception as error:
            await self._publish(EventEnvelope(
                EventType.RECONCILIATION_FAILED,
                "execution",
                {"error_type": type(error).__name__, "reason": str(error)},
            ))
            raise ReconciliationRequiredError(
                "venue reconciliation failed; trading remains halted"
            ) from error

        if not isinstance(report, Mapping):
            raise ReconciliationRequiredError(
                "venue reconciliation returned an invalid report; trading remains halted"
            )
        complete = report.get("complete") is True and report.get("history_complete") is True
        if not complete:
            reason = str(report.get("reason") or "venue history coverage is incomplete")
            await self._publish(EventEnvelope(
                EventType.RECONCILIATION_FAILED,
                "execution",
                {
                    "reason": reason,
                    "open_orders": len(report.get("open_orders") or ()),
                    "positions": len(report.get("positions") or ()),
                    "history_complete": False,
                },
            ))
            raise ReconciliationRequiredError(
                f"{reason}; trading remains halted"
            )

        await self._publish(EventEnvelope(
            EventType.RECONCILIATION_COMPLETED,
            "execution",
            {
                "open_orders": len(report.get("open_orders", ())),
                "positions": len(report.get("positions", ())),
                "recent_fills": len(report.get("recent_fills") or ()),
                "history_complete": True,
            },
        ))
        self._confirm_reconciled(report)
        return report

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
            except asyncio.CancelledError:
                self._reconciliation_required = True
                self._reconciliation_proposal_id = proposal.proposal_id
                try:
                    await self._publish(EventEnvelope(
                        EventType.ORDER_UNKNOWN, "execution",
                        {
                            "proposal_id": str(proposal.proposal_id),
                            "error_type": "CancelledError",
                            "reconciliation_required": True,
                        },
                        causation_id=authorization.authorization_id,
                        instrument_id=proposal.instrument_id,
                    ))
                except Exception as persistence_error:
                    raise ReconciliationRequiredError(
                        "execution was interrupted and the unknown-order event could not be recorded; "
                        "reconcile venue state before any further submission",
                        proposal_id=proposal.proposal_id,
                    ) from persistence_error
                raise
            except ExecutionRejected as error:
                self._execution.release_definitive_rejection(proposal.proposal_id)
                await self._publish(EventEnvelope(
                    EventType.ORDER_REJECTED, "execution",
                    {
                        "proposal_id": str(proposal.proposal_id),
                        "error_type": type(error).__name__,
                        "reason": str(error),
                        "reconciliation_required": False,
                    },
                    causation_id=authorization.authorization_id,
                    instrument_id=proposal.instrument_id,
                ))
                outcomes.append(PipelineOutcome(
                    proposal.proposal_id, False, str(error)
                ))
                continue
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
            except asyncio.CancelledError:
                self._reconciliation_required = True
                self._reconciliation_proposal_id = proposal.proposal_id
                self._reconciliation_venue_order_id = venue_order_id
                try:
                    await self._publish(EventEnvelope(
                        EventType.ORDER_UNKNOWN, "execution",
                        {
                            "proposal_id": str(proposal.proposal_id),
                            "venue_order_id": venue_order_id,
                            "error_type": "CancelledErrorDuringAcknowledgement",
                            "reconciliation_required": True,
                        },
                        causation_id=authorization.authorization_id,
                        instrument_id=proposal.instrument_id,
                    ))
                except Exception as persistence_error:
                    raise ReconciliationRequiredError(
                        "order was submitted but acknowledgement publication was cancelled and "
                        "the unknown-order event could not be recorded; reconcile before further submissions",
                        proposal_id=proposal.proposal_id,
                        venue_order_id=venue_order_id,
                    ) from persistence_error
                raise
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
