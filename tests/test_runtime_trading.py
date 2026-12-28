from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from autotrader.persistence.models import FillRecord, OrderRecord
from autotrader.persistence.store import SqlAlchemyEventStore
from autotrader.runtime.trading import verify_spot_recovery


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
        {"balances": {"USDT": "1000", "BTC": "0"}, "open_orders": ()},
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert safe
    assert "match" in reason
    store.close()


def test_recovery_requires_non_quote_balances_to_match_durable_fills(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'fills.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    order_id = str(uuid4())
    store.upsert_order(OrderRecord(
        id=order_id,
        venue="bybit",
        venue_order_id="venue-1",
        client_order_id=uuid4().hex,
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
        venue_fill_id="fill-1",
        order_id=order_id,
        instrument_id="BTC/USDT",
        quantity=Decimal("0.01"),
        price=Decimal(50000),
        fee=Decimal(0),
        occurred_at=now,
    ))
    safe, reason = verify_spot_recovery(
        {"balances": {"USDT": "500", "BTC": "0.01"}, "open_orders": ()},
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert safe, reason
    safe, reason = verify_spot_recovery(
        {"balances": {"USDT": "500", "BTC": "0.02"}, "open_orders": ()},
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "does not match" in reason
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
        {"balances": {"USDT": "1000", "BTC": "0"}, "open_orders": ()},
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
        {"balances": {"USDT": "500", "BTC": "0.01"}, "open_orders": ()},
        store=store,
        venue="bybit",
        markets=_market(),
    )
    assert not safe
    assert "external orders" in reason
    store.close()
