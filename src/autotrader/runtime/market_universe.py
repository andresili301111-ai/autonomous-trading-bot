"""Load and validate the cloud-produced market universe on the Mac runtime."""
from __future__ import annotations

import json
from typing import Any

from autotrader.market_universe_snapshot import validate_snapshot_document


def load_market_universe_snapshot(
    store: Any,
    *,
    max_age_seconds: int = 3600,
) -> dict[str, Any]:
    """Read the latest B2 object and reject incomplete, empty, or stale snapshots."""
    raw = store.get_bytes("market-universe/latest.json")
    try:
        document = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Backblaze B2 market-universe object is not valid JSON") from error
    validate_snapshot_document(document, max_age_seconds=max_age_seconds)

    groups = document["groups"]
    complete_groups = [
        group for group in groups.values()
        if isinstance(group, dict)
        and group.get("status") == "complete"
        and isinstance(group.get("candidates"), list)
    ]
    if not complete_groups:
        raise ValueError("market-universe snapshot contains no complete exchange groups")

    actual_count = sum(len(group["candidates"]) for group in groups.values())
    if actual_count != document["total_candidates"]:
        raise ValueError("market-universe snapshot candidate count does not match its contents")
    for group in complete_groups:
        for candidate in group["candidates"]:
            if not isinstance(candidate, dict) or not isinstance(candidate.get("symbol"), str) or not candidate["symbol"]:
                raise ValueError("market-universe snapshot contains a candidate without a symbol")
    return document
