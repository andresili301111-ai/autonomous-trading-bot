from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.runtime.trading import run_demo_trading_cycle


STEPS = [
    "-0.1", "0.1", "0.2", "-0.1", "0.2", "0.2", "-0.1", "-0.1",
    "-0.1", "0.2", "-0.05", "-0.05", "0.2", "0.2", "-0.1", "0.2",
    "0.1", "-0.05", "-0.05", "-0.1", "-0.1", "0.1", "-0.1", "0.2",
    "-0.05", "0.2", "-0.1", "-0.1", "-0.1", "-0.05", "-0.05", "0.2",
    "-0.05", "-0.1", "-0.05", "-0.1", "-0.1", "0.2", "-0.05", "0.2",
    "0.1", "0.2", "-0.05", "0.2", "0.2", "-0.05",
]


def bullish_cross_candles():
    closes = [Decimal(100) - Decimal(index) * Decimal("0.2") for index in range(15)]
    for step in STEPS:
        closes.append(closes[-1] + Decimal(step))
    rows = [
        [
            index * 300000,
            close,
            close + Decimal(1),
            close - Decimal(1),
            close,
            Decimal(10),
        ]
        for index, close in enumerate(closes)
    ]
    # The exchange's final row is still forming; the cycle must ignore it.
    rows.append([
        len(rows) * 300000,
        closes[-1],
        closes[-1] + Decimal("0.2"),
        closes[-1] - Decimal("0.2"),
        closes[-1],
        Decimal(1),
    ])
    return rows


class FakeExchange:
    def __init__(self):
        self.has = {"fetchOrderTrades": True}

    async def load_markets(self):
        return {
            "BTC/USDT": {
                "symbol": "BTC/USDT",
                "base": "BTC",
                "quote": "USDT",
                "type": "spot",
                "spot": True,
                "active": True,
                "limits": {
                    "amount": {"min": "0.0001"},
                    "price": {},
                    "cost": {"min": "5"},
                },
            }
        }

    async def fetch_tickers(self, symbols):
        return {
            "BTC/USDT": {
                "last": "100",
                "ask": "100.1",
                "quoteVolume": "1000000",
                "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
            }
        }

    async def fetch_balance(self):
        return {
            "total": {"USDT": "1000"},
            "free": {"USDT": "1000"},
        }

    async def fetch_ohlcv(self, symbol, timeframe, limit):
        assert symbol == "BTC/USDT"
        assert timeframe == "5m"
        return bullish_cross_candles()


class FakeMarketAdapter:
    @staticmethod
    def _market_record(symbol, market):
        return {
            **market,
            "limits": {
                "amount": {"min": "0.0001"},
                "price": {},
                "cost": {"min": "5"},
            },
        }


class FakeLifecycle:
    def __init__(self, events):
        self.events = events
        self.submitted = []
        self.refreshed = []

    async def submit(self, authorization):
        self.events.append("submit")
        self.submitted.append(authorization)
        return "bybit-demo-order-1"

    async def refresh_order(self, venue_order_id, instrument_id):
        self.refreshed.append((venue_order_id, instrument_id))

    async def reconcile(self):
        return {
            "complete": True,
            "history_complete": True,
            "balances": {"USDT": "1000", "BTC": "0"},
            "open_orders": (),
        }


class FakeEventStore:
    def append(self, event):
        return None

    def read_after(self, *, limit=500, event_type=None):
        return []

    def list_orders(self, *, venue=None, limit=500):
        return []

    def list_fills(self, *, venue=None, limit=500):
        return []


@pytest.mark.asyncio
async def test_demo_cycle_runs_strategy_risk_gate_and_submits_protected_demo_order():
    events = []
    lifecycle = FakeLifecycle(events)
    progress = []
    anchors = []

    def persist_progress(value):
        events.append("persist_progress")
        progress.append(value)

    def persist_anchors(value):
        anchors.append(value)

    result = await run_demo_trading_cycle(
        exchange=FakeExchange(),
        market_adapter=FakeMarketAdapter(),
        lifecycle=lifecycle,
        store=FakeEventStore(),
        market_universe={
            "groups": {
                "bybit:spot": {
                    "status": "complete",
                    "candidates": [{"symbol": "BTC/USDT"}],
                }
            }
        },
        last_processed={},
        risk_anchors={},
        max_symbols=1,
        allowed_symbols=("BTC/USDT",),
        max_order_notional=Decimal(10),
        persist_progress=persist_progress,
        persist_risk_anchors=persist_anchors,
    )

    assert len(lifecycle.submitted) == 1
    authorization = lifecycle.submitted[0]
    assert authorization.instrument_id == "BTC/USDT"
    assert authorization.side.value == "buy"
    assert authorization.stop_loss_price is not None
    assert authorization.take_profit_price is not None
    assert authorization.order_type == "limit"
    assert authorization.time_in_force == "IOC"
    assert lifecycle.refreshed == [("bybit-demo-order-1", "BTC/USDT")]
    assert result["outcomes"][0]["approved"] is True
    assert result["outcomes"][0]["venue_order_id"] == "bybit-demo-order-1"
    assert progress and "BTC/USDT" in progress[0]
    assert anchors and anchors[0]["utc_day"]
    assert events.index("persist_progress") < events.index("submit")
