from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from autotrader.application.lifecycle import EngineLifecycle, EngineState
from autotrader.contracts import Side
from autotrader.engine.event_bus import EventBus
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.risk_gate import IndependentRiskGate
from autotrader.engine.signals import AccountMode, ExecutionAuthorization, SignalProposal
from autotrader.execution.coordinator import ExecutionCoordinator
from autotrader.execution.errors import OrderNotSubmitted


def make_proposal() -> SignalProposal:
    return SignalProposal("BTC/USDT", Side.BUY, Decimal("0.1"), Decimal("0.8"),
                          "model-v1", datetime.now(timezone.utc), "unit test")


def test_event_envelope_is_immutable_and_requires_aware_time() -> None:
    event = EventEnvelope(EventType.MARKET_DATA, "unit-test", {"price": 10})
    with pytest.raises(TypeError):
        event.payload["price"] = 11
    with pytest.raises(ValueError, match="timezone"):
        EventEnvelope(EventType.MARKET_DATA, "unit-test", {}, occurred_at=datetime.now())


def test_event_payload_is_deeply_immutable() -> None:
    source = {"nested": {"items": [1, 2]}}
    event = EventEnvelope(EventType.MARKET_DATA, "test", source)
    source["nested"]["items"].append(3)
    with pytest.raises(TypeError):
        event.payload["nested"]["items"][0] = 9
    assert event.payload["nested"]["items"] == (1, 2)


def test_risk_gate_fails_closed_and_can_reduce_quantity() -> None:
    gate = IndependentRiskGate(lambda signal, state: (True, Decimal("0.04"), "ok"),
                               policy_version="risk-1")
    result = gate.authorize(make_proposal(), {})
    assert result.approved and result.authorization is not None
    assert result.authorization.approved_quantity == Decimal("0.04")
    gate.emergency_stop()
    assert not gate.authorize(make_proposal(), {}).approved


def test_risk_gate_rejects_quantity_expansion_and_exceptions() -> None:
    expanding = IndependentRiskGate(lambda signal, state: (True, Decimal(1), "bad"),
                                    policy_version="risk-1")
    assert not expanding.authorize(make_proposal(), {}).approved
    broken = IndependentRiskGate(lambda signal, state: 1 / 0, policy_version="risk-1")
    assert not broken.authorize(make_proposal(), {}).approved


def test_execution_requires_fresh_demo_authorization_and_is_one_shot() -> None:
    class DemoAdapter:
        account_mode = AccountMode.DEMO
        async def submit(self, authorization):
            return "demo-order-1"

    signal = make_proposal()
    now = datetime.now(timezone.utc)
    auth = ExecutionAuthorization(signal.proposal_id, signal.instrument_id, signal.side,
                                  Decimal("0.05"), AccountMode.DEMO, now,
                                  now + timedelta(seconds=30), uuid4(), "risk-1")
    coordinator = ExecutionCoordinator(DemoAdapter())
    assert asyncio.run(coordinator.submit(auth)) == "demo-order-1"
    with pytest.raises(ValueError, match="consumed"):
        asyncio.run(coordinator.submit(auth))


def test_execution_rejects_non_demo_adapter_and_expired_authorization() -> None:
    class LiveAdapter:
        account_mode = "live"
    with pytest.raises(ValueError, match="Demo"):
        ExecutionCoordinator(LiveAdapter())

    class DemoAdapter:
        account_mode = AccountMode.DEMO
        async def submit(self, authorization):
            raise AssertionError("expired authorization must not reach adapter")
    now = datetime.now(timezone.utc)
    signal = make_proposal()
    expired = ExecutionAuthorization(signal.proposal_id, signal.instrument_id, signal.side,
                                     Decimal("0.01"), AccountMode.DEMO,
                                     now - timedelta(seconds=10), now - timedelta(seconds=1),
                                     uuid4(), "risk-1")
    with pytest.raises(ValueError, match="expired"):
        asyncio.run(ExecutionCoordinator(DemoAdapter()).submit(expired))


def test_event_bus_delivers_and_closes() -> None:
    async def scenario() -> None:
        bus = EventBus(maxsize=1)
        event = EventEnvelope(EventType.MARKET_DATA, "test", {})
        await bus.publish(event)
        consumer = bus.consume()
        received = await anext(consumer)
        assert received.event_id == event.event_id
        bus.close()
        await consumer.aclose()
        with pytest.raises(RuntimeError, match="closed"):
            await bus.publish(event)
    asyncio.run(scenario())


def test_lifecycle_start_and_stop_are_ordered() -> None:
    calls: list[str] = []
    async def start_a(): calls.append("start-a")
    async def start_b(): calls.append("start-b")
    async def stop_a(): calls.append("stop-a")
    async def stop_b(): calls.append("stop-b")
    lifecycle = EngineLifecycle(startup=[start_a, start_b], shutdown=[stop_a, stop_b])
    async def scenario() -> None:
        await lifecycle.start()
        assert lifecycle.state is EngineState.RUNNING
        await lifecycle.stop()
        assert lifecycle.state is EngineState.STOPPED
    asyncio.run(scenario())
    assert calls == ["start-a", "start-b", "stop-b", "stop-a"]


def test_pipeline_wires_strategy_risk_events_and_demo_execution() -> None:
    from autotrader.engine.pipeline import TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class DemoAdapter:
        account_mode = AccountMode.DEMO
        async def submit(self, authorization):
            return "venue-demo-123"
        async def reconcile(self):
            return {"complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": ()}

    class EventStore:
        def __init__(self):
            self.events = []
        def append(self, event):
            self.events.append(event)
            return True

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        store = EventStore()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(DemoAdapter()),
            events=bus,
            event_store=store,
        )
        await pipeline.reconcile()
        outcomes = await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert len(outcomes) == 1 and outcomes[0].approved
        assert outcomes[0].venue_order_id == "venue-demo-123"
        assert len(store.events) == 5
        consumer = bus.consume()
        emitted = [await anext(consumer) for _ in range(5)]
        assert [event.event_type for event in emitted] == [
            EventType.RECONCILIATION_STARTED, EventType.RECONCILIATION_COMPLETED,
            EventType.SIGNAL_PROPOSED, EventType.RISK_APPROVED,
            EventType.ORDER_ACKNOWLEDGED,
        ]
        await consumer.aclose()
        bus.close()

    asyncio.run(scenario())


def test_partial_fills_do_not_clear_remaining_long_position() -> None:
    class Fill:
        symbol = "BTC/USDT"
        side = Side.BUY
        quantity = Decimal("0.1")

    from autotrader.strategies import MovingAverageCross
    strategy = MovingAverageCross("BTC/USDT")
    strategy.on_fill(Fill())
    strategy.on_fill(SimpleNamespace(symbol="BTC/USDT", side=Side.SELL, quantity=Decimal("0.04")))
    assert strategy._position_quantity == Decimal("0.06")



def test_pipeline_requires_fresh_risk_snapshot_after_successful_submission() -> None:
    from autotrader.engine.pipeline import TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal(), make_proposal()]

    class DemoAdapter:
        account_mode = AccountMode.DEMO
        def __init__(self):
            self.submissions = 0
        async def submit(self, authorization):
            self.submissions += 1
            return f"demo-order-{self.submissions}"
        async def reconcile(self):
            return {"complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": ()}

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        adapter = DemoAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
        )
        await pipeline.reconcile()
        outcomes = await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert adapter.submissions == 1
        assert [outcome.approved for outcome in outcomes] == [True, False]
        assert "fresh account risk snapshot required" in outcomes[1].reason
        consumer = bus.consume()
        emitted = [await anext(consumer) for _ in range(7)]
        assert emitted[-1].event_type is EventType.RISK_REJECTED
        await consumer.aclose()
        bus.close()

    asyncio.run(scenario())



def test_lifecycle_attempts_every_shutdown_hook_after_failure() -> None:
    calls: list[str] = []

    async def start_a(): calls.append("start-a")
    async def start_b(): calls.append("start-b")
    async def stop_a(): calls.append("stop-a")
    async def stop_b():
        calls.append("stop-b")
        raise RuntimeError("cleanup failed")

    lifecycle = EngineLifecycle(startup=[start_a, start_b], shutdown=[stop_a, stop_b])

    async def scenario() -> None:
        await lifecycle.start()
        with pytest.raises(RuntimeError, match="cleanup failed"):
            await lifecycle.stop()
        assert lifecycle.state is EngineState.FAILED

    asyncio.run(scenario())
    assert calls == ["start-a", "start-b", "stop-b", "stop-a"]


def test_lifecycle_startup_failure_rolls_back_only_completed_hooks_once() -> None:
    calls: list[str] = []

    async def start_a(): calls.append("start-a")
    async def start_b():
        calls.append("start-b")
        raise RuntimeError("startup failed")
    async def stop_a(): calls.append("stop-a")
    async def stop_b(): calls.append("stop-b")

    lifecycle = EngineLifecycle(startup=[start_a, start_b], shutdown=[stop_a, stop_b])

    async def scenario() -> None:
        with pytest.raises(RuntimeError, match="startup failed"):
            await lifecycle.start()
        assert lifecycle.state is EngineState.FAILED
        await lifecycle.stop()
        assert lifecycle.state is EngineState.STOPPED

    asyncio.run(scenario())
    assert calls == ["start-a", "start-b", "stop-a"]



def test_event_bus_close_releases_publishers_waiting_on_full_queue() -> None:
    async def scenario() -> None:
        bus = EventBus(maxsize=1)
        first = EventEnvelope(EventType.MARKET_DATA, "test", {"n": 1})
        second = EventEnvelope(EventType.MARKET_DATA, "test", {"n": 2})
        await bus.publish(first)
        blocked_publisher = asyncio.create_task(bus.publish(second))
        await asyncio.sleep(0)
        assert not blocked_publisher.done()

        bus.close()
        with pytest.raises(RuntimeError, match="event bus is closed"):
            await asyncio.wait_for(blocked_publisher, timeout=1)

        consumer = bus.consume()
        assert (await anext(consumer)).event_id == first.event_id
        await consumer.aclose()

    asyncio.run(scenario())



def test_execution_rejects_new_authorization_for_already_submitted_proposal() -> None:
    class DemoAdapter:
        account_mode = AccountMode.DEMO
        async def submit(self, authorization):
            return "demo-order"

    signal = make_proposal()
    coordinator = ExecutionCoordinator(DemoAdapter())
    first = ExecutionAuthorization.issue(signal, Decimal("0.05"), "risk-1")
    second = ExecutionAuthorization.issue(signal, Decimal("0.04"), "risk-1")

    assert asyncio.run(coordinator.submit(first)) == "demo-order"
    with pytest.raises(ValueError, match="proposal has already been submitted"):
        asyncio.run(coordinator.submit(second))


def test_execution_keeps_proposal_reserved_after_ambiguous_adapter_failure() -> None:
    class UncertainDemoAdapter:
        account_mode = AccountMode.DEMO
        async def submit(self, authorization):
            raise TimeoutError("venue response timed out")

    signal = make_proposal()
    coordinator = ExecutionCoordinator(UncertainDemoAdapter())
    first = ExecutionAuthorization.issue(signal, Decimal("0.05"), "risk-1")
    second = ExecutionAuthorization.issue(signal, Decimal("0.05"), "risk-1")

    with pytest.raises(TimeoutError, match="timed out"):
        asyncio.run(coordinator.submit(first))
    with pytest.raises(ValueError, match="unknown outcome"):
        asyncio.run(coordinator.submit(second))



def test_pipeline_halts_after_ambiguous_submission_until_reconciliation_is_confirmed() -> None:
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class DemoAdapter:
        account_mode = AccountMode.DEMO
        def __init__(self):
            self.submissions = 0
        async def submit(self, authorization):
            self.submissions += 1
            if self.submissions == 1:
                raise TimeoutError("venue response timed out")
            return "demo-order-reconciled"

        async def reconcile(self):
            return {
                "complete": True,
                "history_complete": True,
                "open_orders": (),
                "positions": (),
                "recent_fills": (),
            }

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        adapter = DemoAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
        )
        await pipeline.reconcile()
        with pytest.raises(ReconciliationRequiredError, match="outcome is unknown"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert adapter.submissions == 1

        await pipeline.reconcile()
        outcomes = await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert outcomes[0].approved
        assert adapter.submissions == 2
        bus.close()

    asyncio.run(scenario())


def test_pipeline_halts_if_acknowledgement_cannot_be_persisted() -> None:
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class DemoAdapter:
        account_mode = AccountMode.DEMO
        def __init__(self):
            self.submissions = 0
        async def submit(self, authorization):
            self.submissions += 1
            return "venue-order-ack-failed"
        async def reconcile(self):
            return {"complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": ()}

    class FailingEventStore:
        def __init__(self):
            self.count = 0
        def append(self, event):
            self.count += 1
            if event.event_type is EventType.ORDER_ACKNOWLEDGED:
                raise OSError("database unavailable")

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        adapter = DemoAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
            event_store=FailingEventStore(),
        )
        await pipeline.reconcile()
        with pytest.raises(ReconciliationRequiredError, match="order was submitted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert adapter.submissions == 1
        assert pipeline._reconciliation_required
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert adapter.submissions == 1
        bus.close()

    asyncio.run(scenario())



def test_pipeline_keeps_trading_halted_when_reconciliation_history_is_incomplete():
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class IncompleteDemoAdapter:
        account_mode = AccountMode.DEMO

        def __init__(self):
            self.reconcile_calls = 0

        async def submit(self, authorization):
            raise TimeoutError("unknown venue outcome")

        async def reconcile(self):
            self.reconcile_calls += 1
            if self.reconcile_calls == 1:
                return {
                    "complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": (),
                }
            return {
                "complete": False,
                "history_complete": False,
                "open_orders": (),
                "positions": (),
                "reason": "closed-order history is unavailable",
            }

    async def scenario() -> None:
        bus = EventBus(maxsize=20)
        adapter = IncompleteDemoAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
        )
        await pipeline.reconcile()
        with pytest.raises(ReconciliationRequiredError):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        with pytest.raises(ReconciliationRequiredError, match="history is unavailable"):
            await pipeline.reconcile()
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        bus.close()

    asyncio.run(scenario())



def test_pipeline_distinguishes_definite_rejection_from_unknown_order_outcome():
    from autotrader.engine.pipeline import TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class RejectingDemoAdapter:
        account_mode = AccountMode.DEMO

        def __init__(self):
            self.submissions = 0

        async def submit(self, authorization):
            self.submissions += 1
            raise OrderNotSubmitted("local precision check rejected the order")

        async def reconcile(self):
            return {"complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": ()}

    async def scenario() -> None:
        bus = EventBus(maxsize=20)
        adapter = RejectingDemoAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
        )
        await pipeline.reconcile()
        first = await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert len(first) == 1 and not first[0].approved
        assert first[0].reason.startswith("local precision")
        second = await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert len(second) == 1 and not second[0].approved
        assert adapter.submissions == 2
        consumer = bus.consume()
        events = [await anext(consumer) for _ in range(8)]
        assert events[4].event_type is EventType.ORDER_REJECTED
        assert events[7].event_type is EventType.ORDER_REJECTED
        await consumer.aclose()
        bus.close()

    asyncio.run(scenario())



def test_pipeline_halts_after_ambiguous_cancel_response():
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class CancelTimeoutAdapter:
        account_mode = AccountMode.DEMO

        def __init__(self):
            self.reconcile_calls = 0

        async def submit(self, authorization):
            return "demo-order"

        async def cancel_order(self, venue_order_id, instrument_id):
            raise TimeoutError("cancel response timed out")

        async def reconcile(self):
            self.reconcile_calls += 1
            if self.reconcile_calls == 1:
                return {"complete": True, "history_complete": True,
                        "open_orders": (), "positions": (), "recent_fills": ()}
            return {"complete": False, "history_complete": False,
                    "open_orders": (), "positions": (),
                    "reason": "cancelled order history not confirmed"}

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(CancelTimeoutAdapter()),
            events=bus,
        )
        await pipeline.reconcile()
        with pytest.raises(ReconciliationRequiredError, match="cancel outcome is unknown"):
            await pipeline.cancel_order("demo-order", "BTC/USDT")
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        consumer = bus.consume()
        emitted = [await anext(consumer) for _ in range(3)]
        assert emitted[-1].event_type is EventType.ORDER_CANCEL_UNKNOWN
        await consumer.aclose()
        bus.close()

    asyncio.run(scenario())



def test_pipeline_rejects_nonterminal_cancel_confirmation():
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class NonterminalCancelAdapter:
        account_mode = AccountMode.DEMO

        async def submit(self, authorization):
            return "demo-order"

        async def cancel_order(self, venue_order_id, instrument_id):
            return SimpleNamespace(status="open", filled=Decimal(0), remaining=Decimal(1))

        async def reconcile(self):
            return {"complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": ()}

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(NonterminalCancelAdapter()),
            events=bus,
        )
        await pipeline.reconcile()
        with pytest.raises(ReconciliationRequiredError, match="terminal cancel state"):
            await pipeline.cancel_order("demo-order", "BTC/USDT")
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        bus.close()

    asyncio.run(scenario())


def test_lifecycle_startup_cancellation_rolls_back_completed_hooks():
    calls: list[str] = []
    entered = asyncio.Event()
    release = asyncio.Event()

    async def start_a(): calls.append("start-a")

    async def start_b():
        calls.append("start-b")
        entered.set()
        await release.wait()

    async def stop_a(): calls.append("stop-a")
    async def stop_b(): calls.append("stop-b")

    lifecycle = EngineLifecycle(startup=[start_a, start_b], shutdown=[stop_a, stop_b])

    async def scenario() -> None:
        task = asyncio.create_task(lifecycle.start())
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert lifecycle.state is EngineState.FAILED

    asyncio.run(scenario())
    assert calls == ["start-a", "start-b", "stop-a"]


def test_pipeline_halts_when_submission_task_is_cancelled_mid_request():
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class BlockingDemoAdapter:
        account_mode = AccountMode.DEMO

        def __init__(self):
            self.entered = asyncio.Event()
            self.submissions = 0

        async def submit(self, authorization):
            self.submissions += 1
            self.entered.set()
            await asyncio.Event().wait()
            return "possibly-accepted-order"

        async def reconcile(self):
            return {"complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": ()}

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        adapter = BlockingDemoAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
        )
        await pipeline.reconcile()
        task = asyncio.create_task(pipeline.process_snapshot({"last": 100}, {"equity": "1000"}))
        await adapter.entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert pipeline._reconciliation_required
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert adapter.submissions == 1

        consumer = bus.consume()
        emitted = [await anext(consumer) for _ in range(5)]
        assert emitted[-1].event_type is EventType.ORDER_UNKNOWN
        await consumer.aclose()
        bus.close()

    asyncio.run(scenario())


def test_pipeline_halts_when_cancel_task_is_cancelled_mid_request():
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class BlockingCancelAdapter:
        account_mode = AccountMode.DEMO

        def __init__(self):
            self.entered = asyncio.Event()

        async def submit(self, authorization):
            return "demo-order"

        async def cancel_order(self, venue_order_id, instrument_id):
            self.entered.set()
            await asyncio.Event().wait()

        async def reconcile(self):
            return {"complete": True, "history_complete": True,
                    "open_orders": (), "positions": (), "recent_fills": ()}

    async def scenario() -> None:
        bus = EventBus(maxsize=10)
        adapter = BlockingCancelAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
        )
        await pipeline.reconcile()
        task = asyncio.create_task(pipeline.cancel_order("demo-order", "BTC/USDT"))
        await adapter.entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert pipeline._reconciliation_required
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})

        consumer = bus.consume()
        emitted = [await anext(consumer) for _ in range(3)]
        assert emitted[-1].event_type is EventType.ORDER_CANCEL_UNKNOWN
        await consumer.aclose()
        bus.close()

    asyncio.run(scenario())


def test_lifecycle_shutdown_finishes_all_hooks_when_cancelled():
    calls: list[str] = []
    entered = asyncio.Event()
    release = asyncio.Event()

    async def start_a(): calls.append("start-a")
    async def start_b(): calls.append("start-b")

    async def stop_a(): calls.append("stop-a")

    async def stop_b():
        calls.append("stop-b-start")
        entered.set()
        await release.wait()
        calls.append("stop-b-finished")

    lifecycle = EngineLifecycle(startup=[start_a, start_b], shutdown=[stop_a, stop_b])

    async def scenario() -> None:
        await lifecycle.start()
        task = asyncio.create_task(lifecycle.stop())
        await entered.wait()
        task.cancel()
        await asyncio.sleep(0)
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert lifecycle.state is EngineState.FAILED

    asyncio.run(scenario())
    assert calls == [
        "start-a", "start-b", "stop-b-start", "stop-b-finished", "stop-a"
    ]


def test_pipeline_halts_when_acknowledgement_publish_is_cancelled():
    from autotrader.engine.pipeline import ReconciliationRequiredError, TradingPipeline

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    class AcceptedDemoAdapter:
        account_mode = AccountMode.DEMO

        def __init__(self):
            self.submissions = 0

        async def submit(self, authorization):
            self.submissions += 1
            return "accepted-before-ack"

        async def reconcile(self):
            return {"complete": False, "history_complete": False, "reason": "history incomplete"}

    class BlockingAcknowledgementBus:
        def __init__(self):
            self.entered = asyncio.Event()
            self.events = []

        async def publish(self, event):
            if event.event_type is EventType.ORDER_ACKNOWLEDGED:
                self.entered.set()
                await asyncio.Event().wait()
            self.events.append(event)

    async def scenario() -> None:
        bus = BlockingAcknowledgementBus()
        adapter = AcceptedDemoAdapter()
        pipeline = TradingPipeline(
            strategy=Strategy(),
            risk_gate=IndependentRiskGate(
                lambda signal, state: (True, Decimal("0.05"), "approved"),
                policy_version="risk-1",
            ),
            execution=ExecutionCoordinator(adapter),
            events=bus,
            require_startup_reconciliation=False,
        )
        task = asyncio.create_task(pipeline.process_snapshot({"last": 100}, {"equity": "1000"}))
        await bus.entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert pipeline._reconciliation_required
        assert pipeline._reconciliation_venue_order_id == "accepted-before-ack"
        assert bus.events[-1].event_type is EventType.ORDER_UNKNOWN
        with pytest.raises(ReconciliationRequiredError, match="halted"):
            await pipeline.process_snapshot({"last": 100}, {"equity": "1000"})
        assert adapter.submissions == 1

    asyncio.run(scenario())


def test_lifecycle_accepts_future_returning_shutdown_hooks():
    calls: list[str] = []

    async def start_hook():
        calls.append("start")

    def shutdown_hook():
        calls.append("shutdown")
        future = asyncio.get_running_loop().create_future()
        future.set_result(None)
        return future

    lifecycle = EngineLifecycle(startup=[start_hook], shutdown=[shutdown_hook])

    async def scenario() -> None:
        await lifecycle.start()
        await lifecycle.stop()

    asyncio.run(scenario())
    assert calls == ["start", "shutdown"]


def test_lifecycle_retries_only_shutdown_hooks_that_failed():
    calls: list[str] = []
    attempts = 0

    async def start_a(): calls.append("start-a")
    async def start_b(): calls.append("start-b")
    async def stop_a(): calls.append("stop-a")

    async def stop_b():
        nonlocal attempts
        attempts += 1
        calls.append(f"stop-b-{attempts}")
        if attempts == 1:
            raise RuntimeError("temporary cleanup failure")

    lifecycle = EngineLifecycle(startup=[start_a, start_b], shutdown=[stop_a, stop_b])

    async def scenario() -> None:
        await lifecycle.start()
        with pytest.raises(RuntimeError, match="temporary cleanup failure"):
            await lifecycle.stop()
        assert lifecycle.state is EngineState.FAILED
        await lifecycle.stop()
        assert lifecycle.state is EngineState.STOPPED

    asyncio.run(scenario())
    assert calls == [
        "start-a", "start-b", "stop-b-1", "stop-a", "stop-b-2"
    ]


def test_lifecycle_retries_failed_startup_rollback_hook():
    calls: list[str] = []
    attempts = 0

    async def start_a(): calls.append("start-a")

    async def start_b():
        calls.append("start-b")
        raise RuntimeError("startup failed")

    async def stop_a():
        nonlocal attempts
        attempts += 1
        calls.append(f"stop-a-{attempts}")
        if attempts == 1:
            raise RuntimeError("rollback failed")

    lifecycle = EngineLifecycle(startup=[start_a, start_b], shutdown=[stop_a])

    async def scenario() -> None:
        with pytest.raises(RuntimeError, match="startup failed"):
            await lifecycle.start()
        assert lifecycle.state is EngineState.FAILED
        await lifecycle.stop()
        assert lifecycle.state is EngineState.STOPPED

    asyncio.run(scenario())
    assert calls == ["start-a", "start-b", "stop-a-1", "stop-a-2"]
