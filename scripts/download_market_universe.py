"""Download and freshness-check the latest cloud market-universe snapshot on Mac."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

from autotrader.market_universe_snapshot import validate_snapshot_document
from autotrader.storage.b2 import B2ObjectStore


OBJECT_KEY = "market-universe/latest.json"
DESTINATION = Path(".local/market-universe/latest.json")


def main() -> None:
    load_dotenv(override=False)
    store = B2ObjectStore.from_env()
    raw = store.get_bytes(OBJECT_KEY)
    document = json.loads(raw)
    max_age = int(os.environ.get("MARKET_UNIVERSE_MAX_AGE_SECONDS", "3600"))
    validate_snapshot_document(document, max_age_seconds=max_age)

    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    temporary = DESTINATION.with_suffix(".json.tmp")
    temporary.write_bytes(raw)
    temporary.replace(DESTINATION)
    print(
        f"Saved {document['total_candidates']} candidates from "
        f"{len(document['groups'])} exchange groups to {DESTINATION}"
    )


if __name__ == "__main__":
    main()
