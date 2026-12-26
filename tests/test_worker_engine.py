from entry import _env_binding, _telegram_webhook_payload, run_backtest_payload


def test_worker_backtest_endpoint_runs_research_engine():
    payload = {
        "symbol": "TEST",
        "bars": [
            {"timestamp": "2026-01-01T00:00:00+00:00", "open": "100", "high": "101", "low": "99", "close": "100", "volume": "1000"},
            {"timestamp": "2026-01-02T00:00:00+00:00", "open": "101", "high": "102", "low": "100", "close": "101", "volume": "1000"},
            {"timestamp": "2026-01-03T00:00:00+00:00", "open": "102", "high": "103", "low": "101", "close": "102", "volume": "1000"},
        ],
        "fast_period": 1,
        "slow_period": 2,
        "quantity": "1",
        "initial_cash": "10000",
        "fee_rate": "0.001",
        "slippage_rate": "0.0005",
    }

    result = run_backtest_payload(payload)

    assert result["mode"] == "research_backtest_only"
    assert result["symbol"] == "TEST"
    assert result["bar_count"] == 3
    assert result["trading_enabled"] is False
    assert "total_return" in result["metrics"]


def test_worker_backtest_requires_explicit_parameters():
    try:
        run_backtest_payload({"symbol": "TEST", "bars": []})
    except ValueError as error:
        assert "missing required fields" in str(error)
    else:
        raise AssertionError("incomplete request must be rejected")



def test_telegram_webhook_payload_uses_expected_secure_configuration():
    payload = _telegram_webhook_payload("valid_secret-123")

    assert payload == {
        "url": "https://autonomous-trading-bot.fernjs44.workers.dev/telegram/webhook",
        "secret_token": "valid_secret-123",
        "allowed_updates": ["message", "edited_message"],
        "drop_pending_updates": False,
    }


def test_telegram_webhook_payload_rejects_invalid_secret():
    try:
        _telegram_webhook_payload("contains spaces")
    except ValueError as error:
        assert "TELEGRAM_WEBHOOK_SECRET" in str(error)
    else:
        raise AssertionError("invalid Telegram webhook secret must be rejected")



def test_worker_environment_binding_supports_mapping_access():
    assert _env_binding({"TELEGRAM_BOT_TOKEN": "token-value"}, "TELEGRAM_BOT_TOKEN") == "token-value"


def test_worker_environment_binding_falls_back_to_attributes():
    class Environment:
        TELEGRAM_WEBHOOK_SECRET = "secret-value"

    assert _env_binding(Environment(), "TELEGRAM_WEBHOOK_SECRET") == "secret-value"
