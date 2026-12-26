#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
api_bridge.py — REST ingestion bridge for Quantum Terminal Pro Dashboard.

This module turns the dashboard into a bot-operations API without breaking the
existing file-adapter model. External bots can push positions, orders, events
and heartbeats through HTTP; the dashboard still reads the same JSON/JSONL
files it already understands.
"""

import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Callable, Dict, Iterable, List, Optional

from flask import Blueprint, jsonify, request


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_path(path: str) -> str:
    return os.path.abspath(os.path.expanduser(path or ""))


def _ensure_parent(path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def _read_json(path: str, default: Any) -> Any:
    path = _resolve_path(path)
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: str, payload: Any) -> str:
    path = _resolve_path(path)
    _ensure_parent(path)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)
    os.replace(tmp, path)
    return path


def _append_jsonl(path: str, rows: Iterable[Dict[str, Any]]) -> str:
    path = _resolve_path(path)
    _ensure_parent(path)
    with open(path, "a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":"), default=str) + "\n")
    return path


def _read_jsonl(path: str, limit: int = 200) -> List[Dict[str, Any]]:
    path = _resolve_path(path)
    if not path or not os.path.exists(path):
        return []
    rows: List[Dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        return []
    return rows[-limit:]


def _positions_to_mapping(payload: Any) -> Dict[str, Dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("positions"), list):
        payload = payload["positions"]
    if isinstance(payload, dict):
        if all(isinstance(v, dict) for v in payload.values()):
            return {str(k): dict(v) for k, v in payload.items()}
        symbol = payload.get("symbol")
        if symbol:
            return {str(symbol): dict(payload)}
    if isinstance(payload, list):
        out: Dict[str, Dict[str, Any]] = {}
        for row in payload:
            if not isinstance(row, dict):
                continue
            symbol = row.get("symbol")
            if symbol:
                out[str(symbol)] = dict(row)
        return out
    return {}


def _rows_from_payload(payload: Any, key: str) -> List[Dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get(key), list):
        payload = payload[key]
    elif isinstance(payload, dict) and isinstance(payload.get("items"), list):
        payload = payload["items"]
    elif isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        return []
    rows = []
    for row in payload:
        if isinstance(row, dict):
            item = dict(row)
            item.setdefault("id", uuid.uuid4().hex)
            item.setdefault("ts", time.time())
            item.setdefault("created_at", _utc_now())
            rows.append(item)
    return rows


def create_api_bridge(config: Dict[str, Any], registry) -> Blueprint:
    bp = Blueprint("api_bridge_v1", __name__, url_prefix="/api/v1")
    api_cfg = config.get("api", {})

    def _expected_token() -> str:
        env_name = api_cfg.get("token_env", "QTP_API_TOKEN")
        return os.environ.get(env_name) or api_cfg.get("token", "")

    max_request_bytes = max(1024, int(api_cfg.get("max_request_bytes", 1_048_576)))

    @bp.before_request
    def enforce_request_limits():
        if request.content_length is not None and request.content_length > max_request_bytes:
            return jsonify({"status": "error", "message": "Request body too large"}), 413
        if request.method in {"POST", "PUT", "PATCH"} and not request.is_json:
            return jsonify({"status": "error", "message": "Content-Type must be application/json"}), 415
        return None

    def _auth_required(fn: Callable):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            token = _expected_token()
            if not token:
                return jsonify({"status": "error", "message": "API authentication is not configured"}), 503
            auth = request.headers.get("Authorization", "")
            supplied = ""
            if auth.lower().startswith("bearer "):
                supplied = auth.split(None, 1)[1].strip()
            supplied = supplied or request.headers.get("X-QTP-Token", "").strip()
            if not supplied or not hmac.compare_digest(supplied.encode("utf-8"), token.encode("utf-8")):
                return jsonify({"status": "error", "message": "Unauthorized"}), 401
            return fn(*args, **kwargs)

        return wrapper

    def _market_or_404(market_key: str) -> Optional[Dict[str, Any]]:
        return registry.markets.get(market_key)

    @bp.route("/status")
    @_auth_required
    def status():
        return jsonify({
            "status": "ok",
            "service": "quantum-terminal-api-bridge",
            "version": "0.2",
            "markets": list(registry.markets.keys()),
            "auth": "enabled",
            "generated_at": _utc_now(),
        })

    @bp.route("/<market_key>/positions", methods=["GET", "POST"])
    @_auth_required
    def positions(market_key: str):
        market = _market_or_404(market_key)
        if not market:
            return jsonify({"status": "error", "message": "Market not found"}), 404
        path = market.get("positions_file", "")
        if request.method == "GET":
            return jsonify({"status": "ok", "path": _resolve_path(path), "positions": _read_json(path, {})})

        rows = _positions_to_mapping(request.get_json(silent=True) or {})
        if not rows:
            return jsonify({"status": "error", "message": "No positions found in payload"}), 400
        written = _write_json(path, rows)
        return jsonify({"status": "ok", "written": written, "count": len(rows), "updated_at": _utc_now()})

    @bp.route("/<market_key>/orders", methods=["GET", "POST"])
    @_auth_required
    def orders(market_key: str):
        market = _market_or_404(market_key)
        if not market:
            return jsonify({"status": "error", "message": "Market not found"}), 404
        path = market.get("orders_file", "")
        if request.method == "GET":
            return jsonify({"status": "ok", "path": _resolve_path(path), "orders": _read_json(path, [])})

        payload = request.get_json(silent=True) or {}
        written = _write_json(path, payload)
        count = len(payload.get("orders", [])) if isinstance(payload, dict) and isinstance(payload.get("orders"), list) else None
        return jsonify({"status": "ok", "written": written, "count": count, "updated_at": _utc_now()})

    @bp.route("/<market_key>/events", methods=["GET", "POST"])
    @_auth_required
    def events(market_key: str):
        market = _market_or_404(market_key)
        if not market:
            return jsonify({"status": "error", "message": "Market not found"}), 404
        path = market.get("trade_events_file", "")
        if request.method == "GET":
            limit = int(request.args.get("limit", 200))
            return jsonify({"status": "ok", "path": _resolve_path(path), "events": _read_jsonl(path, limit)})

        rows = _rows_from_payload(request.get_json(silent=True) or {}, "events")
        if not rows:
            return jsonify({"status": "error", "message": "No events found in payload"}), 400
        written = _append_jsonl(path, rows)
        return jsonify({"status": "ok", "written": written, "count": len(rows), "updated_at": _utc_now()})

    @bp.route("/<market_key>/metrics", methods=["POST"])
    @_auth_required
    def metrics(market_key: str):
        market = _market_or_404(market_key)
        if not market:
            return jsonify({"status": "error", "message": "Market not found"}), 404
        payload = request.get_json(silent=True) or {}
        path = market.get("decision_file", "")
        written = _write_json(path, payload)
        return jsonify({"status": "ok", "written": written, "updated_at": _utc_now()})

    @bp.route("/<market_key>/heartbeat", methods=["POST"])
    @_auth_required
    def heartbeat(market_key: str):
        market = _market_or_404(market_key)
        if not market:
            return jsonify({"status": "error", "message": "Market not found"}), 404
        runtime_dir = _resolve_path(api_cfg.get("runtime_dir", "./runtime"))
        path = os.path.join(runtime_dir, "heartbeats.json")
        heartbeats = _read_json(path, {})
        payload = request.get_json(silent=True) or {}
        heartbeats[market_key] = {
            "market": market_key,
            "ts": time.time(),
            "updated_at": _utc_now(),
            "status": payload.get("status", "ok"),
            "bot": payload.get("bot", market.get("label", market_key)),
            "payload": payload,
        }
        written = _write_json(path, heartbeats)
        return jsonify({"status": "ok", "written": written, "heartbeat": heartbeats[market_key]})

    @bp.route("/<market_key>/actions/pending")
    @_auth_required
    def pending_actions(market_key: str):
        market = _market_or_404(market_key)
        if not market:
            return jsonify({"status": "error", "message": "Market not found"}), 404
        path = market.get("manual_actions_file") or config.get("phase2", {}).get("manual_actions_file", "")
        limit = int(request.args.get("limit", 100))
        actions = _read_jsonl(path, limit)
        return jsonify({"status": "ok", "path": _resolve_path(path), "actions": actions})

    @bp.route("/<market_key>/actions/ack", methods=["POST"])
    @_auth_required
    def ack_action(market_key: str):
        market = _market_or_404(market_key)
        if not market:
            return jsonify({"status": "error", "message": "Market not found"}), 404
        payload = request.get_json(silent=True) or {}
        runtime_dir = _resolve_path(api_cfg.get("runtime_dir", "./runtime"))
        path = os.path.join(runtime_dir, "manual_action_acks.jsonl")
        row = {
            "id": payload.get("id") or payload.get("action_id") or uuid.uuid4().hex,
            "market": market_key,
            "status": payload.get("status", "acknowledged"),
            "message": payload.get("message", ""),
            "ts": time.time(),
            "created_at": _utc_now(),
            "payload": payload,
        }
        written = _append_jsonl(path, [row])
        return jsonify({"status": "ok", "written": written, "ack": row})

    return bp
