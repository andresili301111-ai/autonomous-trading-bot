from datetime import datetime, timezone, timedelta
from decimal import Decimal

import pytest

from autotrader.market_universe_snapshot import (
    build_snapshot_document,
    validate_snapshot_document,
)


def test_build_snapshot_serializes_decimal_candidates_and_counts():
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    document = build_snapshot_document(
        {
            "bybit:spot": {
                "status": "complete",
                "market_count": 2,
                "candidate_count": 1,
                "candidates": [{"symbol": "BTC/USDT", "last": Decimal("123.45")}],
            }
        },
        collected_at=now,
    )
    assert document["schema_version"] == 1
    assert document["total_candidates"] == 1
    assert document["groups"]["bybit:spot"]["candidates"][0]["last"] == "123.45"


def test_build_snapshot_rejects_empty_or_naive_data():
    with pytest.raises(ValueError, match="exchange group"):
        build_snapshot_document({})
    with pytest.raises(ValueError, match="timezone-aware"):
        build_snapshot_document(
            {"bybit:spot": {"candidates": [{"symbol": "BTC/USDT"}]}},
            collected_at=datetime(2026, 12, 28),
        )


def test_validate_snapshot_accepts_fresh_document():
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    document = build_snapshot_document(
        {"bybit:spot": {"candidates": [{"symbol": "BTC/USDT"}]}},
        collected_at=now - timedelta(minutes=5),
    )
    assert validate_snapshot_document(document, now=now, max_age_seconds=600) is document


@pytest.mark.parametrize("age_seconds", [3601, -301])
def test_validate_snapshot_rejects_stale_or_future_document(age_seconds):
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    document = build_snapshot_document(
        {"bybit:spot": {"candidates": [{"symbol": "BTC/USDT"}]}},
        collected_at=now - timedelta(seconds=age_seconds),
    )
    with pytest.raises(ValueError, match="stale or has a future"):
        validate_snapshot_document(document, now=now, max_age_seconds=3600)


def test_validate_snapshot_rejects_wrong_schema_and_invalid_age():
    document = build_snapshot_document(
        {"bybit:spot": {"candidates": [{"symbol": "BTC/USDT"}]}}
    )
    document["schema_version"] = 99
    with pytest.raises(ValueError, match="schema"):
        validate_snapshot_document(document)
    with pytest.raises(ValueError, match="positive integer"):
        validate_snapshot_document(
            build_snapshot_document({"bybit:spot": {"candidates": [{"symbol": "BTC/USDT"}]}}),
            max_age_seconds=0,
        )
