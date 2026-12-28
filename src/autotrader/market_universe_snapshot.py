"""Versioned JSON contract for cloud-produced market-universe snapshots."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any


SCHEMA_VERSION = 1


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("snapshot timestamps must be timezone-aware")
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if is_dataclass(value):
        return _json_safe(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"unsupported snapshot value: {type(value).__name__}")


def build_snapshot_document(
    groups: Mapping[str, Mapping[str, Any]],
    *,
    collected_at: datetime | None = None,
) -> dict[str, Any]:
    """Build a stable, JSON-compatible document from completed venue scans."""
    timestamp = collected_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("collected_at must be timezone-aware")
    if not groups:
        raise ValueError("at least one exchange group is required")

    normalized = _json_safe(groups)
    total_candidates = sum(
        len(group.get("candidates", []))
        for group in normalized.values()
    )
    if total_candidates <= 0:
        raise ValueError("refusing to publish an empty market-universe snapshot")

    return {
        "schema_version": SCHEMA_VERSION,
        "created_at": _json_safe(timestamp),
        "total_candidates": total_candidates,
        "groups": normalized,
    }


def validate_snapshot_document(
    document: Any,
    *,
    now: datetime | None = None,
    max_age_seconds: int = 3600,
) -> dict[str, Any]:
    """Validate schema and freshness before a Mac runtime consumes a snapshot."""
    if not isinstance(document, dict) or document.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported market-universe snapshot schema")
    groups = document.get("groups")
    if not isinstance(groups, dict) or not groups:
        raise ValueError("market-universe snapshot has no exchange groups")
    total = document.get("total_candidates")
    if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
        raise ValueError("market-universe snapshot has no candidates")
    created_raw = document.get("created_at")
    if not isinstance(created_raw, str):
        raise TypeError("market-universe snapshot created_at must be a string")
    try:
        created_at = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("market-universe snapshot created_at is invalid") from error
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise ValueError("market-universe snapshot created_at must include a timezone")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if (
        isinstance(max_age_seconds, bool)
        or not isinstance(max_age_seconds, int)
        or max_age_seconds <= 0
    ):
        raise ValueError("max_age_seconds must be a positive integer")
    age = (current - created_at.astimezone(timezone.utc)).total_seconds()
    if age < -300 or age > max_age_seconds:
        raise ValueError("market-universe snapshot is stale or has a future timestamp")
    return document
