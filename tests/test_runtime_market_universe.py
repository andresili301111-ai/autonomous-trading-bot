from datetime import datetime, timezone, timedelta
import json

import pytest

from autotrader.market_universe_snapshot import build_snapshot_document
from autotrader.runtime.market_universe import load_market_universe_snapshot


class FakeObjectStore:
    def __init__(self, body: bytes):
        self.body = body
        self.requested_key = None

    def get_bytes(self, key: str) -> bytes:
        self.requested_key = key
        return self.body


def _document():
    return build_snapshot_document(
        {
            "okx:spot": {
                "status": "complete",
                "candidates": [{"symbol": "BTC/USDT"}],
            },
            "bybit:spot": {
                "status": "unavailable",
                "candidates": [],
            },
        },
        collected_at=datetime.now(timezone.utc),
    )


def test_loads_latest_b2_snapshot_and_checks_candidate_count():
    store = FakeObjectStore(json.dumps(_document()).encode())

    result = load_market_universe_snapshot(store)

    assert store.requested_key == "market-universe/latest.json"
    assert result["total_candidates"] == 1
    assert result["groups"]["okx:spot"]["candidates"][0]["symbol"] == "BTC/USDT"


def test_rejects_invalid_json():
    with pytest.raises(ValueError, match="valid JSON"):
        load_market_universe_snapshot(FakeObjectStore(b"{broken"))


def test_rejects_snapshot_without_complete_exchange_group():
    document = _document()
    document["groups"]["okx:spot"]["status"] = "unavailable"
    with pytest.raises(ValueError, match="no complete exchange groups"):
        load_market_universe_snapshot(FakeObjectStore(json.dumps(document).encode()))


def test_rejects_mismatched_candidate_count():
    document = _document()
    document["total_candidates"] = 2
    with pytest.raises(ValueError, match="count does not match"):
        load_market_universe_snapshot(FakeObjectStore(json.dumps(document).encode()))


def test_rejects_stale_snapshot():
    document = build_snapshot_document(
        {"okx:spot": {"status": "complete", "candidates": [{"symbol": "BTC/USDT"}]}},
        collected_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    with pytest.raises(ValueError, match="stale or has a future"):
        load_market_universe_snapshot(FakeObjectStore(json.dumps(document).encode()))
