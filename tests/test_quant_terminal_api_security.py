import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "quant-terminal-pro"))
from api_bridge import create_api_bridge


@pytest.fixture
def api_client(tmp_path):
    positions_path = tmp_path / "positions.json"
    runtime_path = tmp_path / "runtime"
    config = {
        "api": {
            "token_env": "QTP_API_TOKEN",
            "runtime_dir": str(runtime_path),
            "max_request_bytes": 1024,
        },
        "phase2": {"manual_actions_file": str(tmp_path / "actions.jsonl")},
    }
    registry = SimpleNamespace(
        markets={
            "okx": {
                "label": "OKX",
                "positions_file": str(positions_path),
                "orders_file": str(tmp_path / "orders.json"),
                "trade_events_file": str(tmp_path / "events.jsonl"),
                "decision_file": str(tmp_path / "decision.json"),
                "manual_actions_file": str(tmp_path / "actions.jsonl"),
            }
        }
    )
    app = Flask(__name__)
    app.register_blueprint(create_api_bridge(config, registry))
    return app.test_client(), positions_path


def test_api_fails_closed_when_token_is_missing(api_client, monkeypatch):
    client, positions_path = api_client
    monkeypatch.delenv("QTP_API_TOKEN", raising=False)

    assert client.get("/api/v1/status").status_code == 503
    response = client.post(
        "/api/v1/okx/positions",
        json={"BTC/USDT": {"entry": 100}},
    )

    assert response.status_code == 503
    assert not positions_path.exists()


def test_api_rejects_invalid_token(api_client, monkeypatch):
    client, positions_path = api_client
    monkeypatch.setenv("QTP_API_TOKEN", "a-strong-test-token")

    response = client.post(
        "/api/v1/okx/positions",
        json={"BTC/USDT": {"entry": 100}},
        headers={"Authorization": "Bearer wrong-token"},
    )

    assert response.status_code == 401
    assert not positions_path.exists()


def test_api_accepts_valid_token_and_writes_positions(api_client, monkeypatch):
    client, positions_path = api_client
    monkeypatch.setenv("QTP_API_TOKEN", "a-strong-test-token")

    status = client.get(
        "/api/v1/status",
        headers={"Authorization": "Bearer a-strong-test-token"},
    )
    response = client.post(
        "/api/v1/okx/positions",
        json={"BTC/USDT": {"entry": 100}},
        headers={"Authorization": "Bearer a-strong-test-token"},
    )

    assert status.status_code == 200
    assert status.get_json()["auth"] == "enabled"
    assert response.status_code == 200
    assert json.loads(positions_path.read_text()) == {"BTC/USDT": {"entry": 100}}


def test_api_rejects_oversized_payload(api_client, monkeypatch):
    client, positions_path = api_client
    monkeypatch.setenv("QTP_API_TOKEN", "a-strong-test-token")

    response = client.post(
        "/api/v1/okx/positions",
        json={"BTC/USDT": {"note": "x" * 2048}},
        headers={"Authorization": "Bearer a-strong-test-token"},
    )

    assert response.status_code == 413
    assert not positions_path.exists()
