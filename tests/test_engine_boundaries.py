from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Side
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.signals import SignalProposal
from autotrader.persistence.store import SqlAlchemyEventStore


def test_event_payload_is_deeply_immutable_and_json_persistable(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'events.db'}")
    store.initialize()
    source = {"nested": {"items": [1, 2]}}
    event = EventEnvelope(EventType.SIGNAL_PROPOSED, "test", source)
    source["nested"]["items"].append(3)
    with pytest.raises(TypeError):
        event.payload["nested"]["items"][0] = 9
    assert store.append(event)
    assert store.read_after()[0].payload == {"nested": {"items": [1, 2]}}


def test_signal_rejects_untyped_side():
    with pytest.raises(ValueError, match="side"):
        SignalProposal("BTC/USDT", "sell", Decimal("0.1"), Decimal("0.5"),
                       "m1", datetime.now(timezone.utc), "bad side")


def test_signal_rejects_non_decimal_quantity():
    with pytest.raises(ValueError, match="Decimal"):
        SignalProposal("BTC/USDT", Side.BUY, 0.1, Decimal("0.5"),
                       "m1", datetime.now(timezone.utc), "bad quantity")
