from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from autotrader.engine.events import EventEnvelope, EventType
from autotrader.persistence.models import FillRecord, OrderRecord
from autotrader.persistence.store import SqlAlchemyEventStore
from autotrader.runtime.trading import verify_spot_recovery




def _acknowledge_order(store, proposal_id: str, venue_order_id: str):
    store.append(EventEnvelope(
        EventType.ORDER_ACKNOWLEDGED,
        "execution",
        {"proposal_id": proposal_id, "venue_order_id": venue_order_id},
        venue="bybit",
        instrument_id="BTC/USDT",
    ))


def _market():
    return {
        "BTC/USDT": {
            "spot": True,
            "base": "BTC",
            "quote": "USDT",
            "limits": {"amount": {"min": "0.0001"}},
        }
    }


def test_clean_demo_spot_account_can_bootstrap(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'clean.db'}")
    store.initialize()
    safe, reason = verify_spot_recovery(
        {"complete": True, "history_complete": True, "balances": {"USDT": "1000", "BTC": "0"}, "open_orders": ()},
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert safe
    assert "match" in reason
    store.close()


def test_recovery_rejects_incomplete_venue_history_even_when_balances_look_clean(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'incomplete-history.db'}")
    store.initialize()
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": False,
            "balances": {"USDT": "1000", "BTC": "0"},
            "open_orders": (),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "history coverage is incomplete" in reason
    store.close()


def test_recovery_requires_non_quote_balances_to_match_durable_fills(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'fills.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    order_id = str(uuid4())
    proposal_id = uuid4()
    store.upsert_order(OrderRecord(
        id=order_id,
        venue="bybit",
        venue_order_id="venue-1",
        client_order_id=proposal_id.hex,
        instrument_id="BTC/USDT",
        side="buy",
        order_type="market",
        status="closed",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal("0.01"),
        updated_at=now,
    ))
    _acknowledge_order(store, str(proposal_id), "venue-1")
    store.record_fill(FillRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_fill_id="fill-1",
        order_id=order_id,
        instrument_id="BTC/USDT",
        quantity=Decimal("0.01"),
        price=Decimal(50000),
        fee=Decimal(0),
        occurred_at=now,
    ))
    proposal_id = uuid4().hex
    store.append(EventEnvelope(
        EventType.ORDER_PROTECTION_REQUESTED,
        "execution",
        {
            "proposal_id": proposal_id,
            "parent_order_id": "venue-1",
            "side": "buy",
            "stop_loss_price": "49000",
            "take_profit_price": "52000",
        },
        venue="bybit",
        instrument_id="BTC/USDT",
    ))
    protection_orders = []
    store.upsert_order(OrderRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_order_id="oco-1",
        client_order_id=f"protection:{proposal_id}:oco",
        instrument_id="BTC/USDT",
        side="sell",
        order_type="market",
        status="open",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal(0),
        updated_at=now,
    ))
    protection_orders.append(SimpleNamespace(venue_order_id="oco-1"))
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "500", "BTC": "0.01"},
            "open_orders": tuple(protection_orders),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert safe, reason
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "500", "BTC": "0.02"},
            "open_orders": tuple(protection_orders),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "does not match" in reason
    store.close()


def test_recovery_holds_when_either_exchange_side_protection_order_is_missing(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'missing-protection.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    order_id = str(uuid4())
    proposal_id = uuid4().hex
    store.upsert_order(OrderRecord(
        id=order_id,
        venue="bybit",
        venue_order_id="entry-1",
        client_order_id=proposal_id,
        instrument_id="BTC/USDT",
        side="buy",
        order_type="limit",
        status="closed",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal("0.01"),
        updated_at=now,
    ))
    _acknowledge_order(store, proposal_id, "entry-1")
    store.record_fill(FillRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_fill_id="entry-fill-1",
        order_id=order_id,
        instrument_id="BTC/USDT",
        quantity=Decimal("0.01"),
        price=Decimal(50000),
        fee=Decimal(0),
        occurred_at=now,
    ))
    store.append(EventEnvelope(
        EventType.ORDER_PROTECTION_REQUESTED,
        "execution",
        {
            "proposal_id": proposal_id,
            "parent_order_id": "entry-1",
            "side": "buy",
            "stop_loss_price": "49000",
            "take_profit_price": "52000",
        },
        venue="bybit",
        instrument_id="BTC/USDT",
    ))
    child_id = f"protection:{proposal_id}:stop_loss"
    store.upsert_order(OrderRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_order_id="sl-1",
        client_order_id=child_id,
        instrument_id="BTC/USDT",
        side="sell",
        order_type="market",
        status="open",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal(0),
        updated_at=now,
    ))
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "500", "BTC": "0.01"},
            "open_orders": (SimpleNamespace(venue_order_id="sl-1"),),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "TP/SL pair is not fully confirmed" in reason
    store.close()


def test_recovery_blocks_unknown_order_outcomes(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'unknown.db'}")
    store.initialize()
    store.upsert_order(OrderRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_order_id=None,
        client_order_id="proposal-unknown",
        instrument_id="BTC/USDT",
        side="buy",
        order_type="market",
        status="submitting",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal(0),
        updated_at=datetime.now(timezone.utc),
    ))
    safe, reason = verify_spot_recovery(
        {"complete": True, "history_complete": True, "balances": {"USDT": "1000", "BTC": "0"}, "open_orders": ()},
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "unknown venue outcome" in reason
    store.close()



def test_recovery_blocks_unknown_open_orders(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'open-order.db'}")
    store.initialize()
    store.upsert_order(OrderRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_order_id="external-order-1",
        client_order_id="manual-order-id",
        instrument_id="BTC/USDT",
        side="buy",
        order_type="limit",
        status="open",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal(0),
        updated_at=datetime.now(timezone.utc),
    ))
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "1000", "BTC": "0"},
            "open_orders": (SimpleNamespace(venue_order_id="external-order-1"),),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "not owned" in reason
    store.close()



def test_recovery_blocks_non_bot_owned_open_spot_inventory(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'external-holdings.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    order_id = str(uuid4())
    store.upsert_order(OrderRecord(
        id=order_id,
        venue="bybit",
        venue_order_id="manual-venue-order",
        client_order_id="manual-order-id",
        instrument_id="BTC/USDT",
        side="buy",
        order_type="market",
        status="closed",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal("0.01"),
        updated_at=now,
    ))
    store.record_fill(FillRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_fill_id="manual-fill",
        order_id=order_id,
        instrument_id="BTC/USDT",
        quantity=Decimal("0.01"),
        price=Decimal(50000),
        fee=Decimal(0),
        occurred_at=now,
    ))
    safe, reason = verify_spot_recovery(
        {"complete": True, "history_complete": True, "balances": {"USDT": "500", "BTC": "0.01"}, "open_orders": ()},
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "unresolved external order" in reason
    store.close()


def test_recovery_accepts_terminal_external_history_and_unmanaged_account_assets(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'legacy-demo-account.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    external_order_id = "external-venue-order"
    order_id = str(uuid4())
    store.upsert_order(OrderRecord(
        id=order_id,
        venue="bybit",
        venue_order_id=external_order_id,
        client_order_id=f"external:{external_order_id}",
        instrument_id="BTC/USDT",
        side="sell",
        order_type="market",
        status="closed",
        quantity=Decimal("0.003733"),
        filled_quantity=Decimal("0.003733"),
        average_price=Decimal(49726),
        updated_at=now,
    ))
    store.record_fill(FillRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_fill_id="external-fill-1",
        order_id=order_id,
        instrument_id="BTC/USDT",
        quantity=Decimal("0.003733"),
        price=Decimal(49726),
        fee=Decimal("0.185627158"),
        occurred_at=now,
    ))
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {
                "USDT": "93564.75276346",
                "BTC": "0.00000057",
                "USDC": "10993.11037671",
                "ARB": "554.768883",
                "NEAR": "0.37230977",
            },
            "open_orders": (),
        },
        store=store,
        venue="bybit",
        markets=_market(),
        managed_symbols=("BTC/USDT",),
    )
    assert safe, reason
    assert "managed Spot balances" in reason
    store.close()


def test_recovery_still_rejects_unresolved_external_order(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'unresolved-external.db'}")
    store.initialize()
    venue_order_id = "external-pending-order"
    store.upsert_order(OrderRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_order_id=venue_order_id,
        client_order_id=f"external:{venue_order_id}",
        instrument_id="BTC/USDT",
        side="buy",
        order_type="limit",
        status="external_fills_only",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal(0),
        updated_at=datetime.now(timezone.utc),
    ))
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "1000", "BTC": "0"},
            "open_orders": (),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "unresolved order not owned" in reason
    store.close()


def test_recovery_rejects_uuid_order_without_durable_acknowledgement(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'uuid-not-owned.db'}")
    store.initialize()
    order_id = str(uuid4())
    store.upsert_order(OrderRecord(
        id=order_id,
        venue="bybit",
        venue_order_id="manual-uuid-order",
        client_order_id=uuid4().hex,
        instrument_id="BTC/USDT",
        side="buy",
        order_type="limit",
        status="open",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal(0),
        updated_at=datetime.now(timezone.utc),
    ))
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "1000", "BTC": "0"},
            "open_orders": (SimpleNamespace(venue_order_id="manual-uuid-order"),),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "not owned" in reason
    store.close()


def test_recovery_holds_when_acknowledged_entry_order_is_still_open(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'acknowledged-entry-open.db'}")
    store.initialize()
    proposal_id = uuid4()
    store.upsert_order(OrderRecord(
        id=str(uuid4()),
        venue="bybit",
        venue_order_id="engine-entry-open",
        client_order_id=proposal_id.hex,
        instrument_id="BTC/USDT",
        side="buy",
        order_type="limit",
        status="open",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal(0),
        updated_at=datetime.now(timezone.utc),
    ))
    _acknowledge_order(store, str(proposal_id), "engine-entry-open")
    safe, reason = verify_spot_recovery(
        {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "1000", "BTC": "0"},
            "open_orders": (SimpleNamespace(venue_order_id="engine-entry-open"),),
        },
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "entry order is still open" in reason
    store.close()
