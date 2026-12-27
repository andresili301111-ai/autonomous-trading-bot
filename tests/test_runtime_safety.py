from autotrader.runtime.recovery import recovery_is_safe
from autotrader.runtime.settings import RuntimeSettings, normalize_database_url


def test_recovery_requires_complete_current_and_historical_coverage():
    assert recovery_is_safe({"complete": True, "history_complete": True})
    assert not recovery_is_safe({"complete": True, "history_complete": False})
    assert not recovery_is_safe({"complete": False, "history_complete": True})
    assert not recovery_is_safe({"complete": True})
    assert not recovery_is_safe({
        "complete": True, "history_complete": True, "unresolved_local_orders": 1
    })


def test_render_postgres_urls_use_psycopg_driver():
    assert normalize_database_url("postgres://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert normalize_database_url("postgresql://u:p@host/db") == "postgresql+psycopg://u:p@host/db"


def test_settings_reject_live_mode_and_partial_demo_credentials(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("ENGINE_API_TOKEN", "x" * 40)
    monkeypatch.setenv("TRADING_MODE", "live")
    try:
        RuntimeSettings.from_env()
    except ValueError as error:
        assert "only supports" in str(error)
    else:
        raise AssertionError("live mode must be rejected")
    monkeypatch.setenv("TRADING_MODE", "demo")
    monkeypatch.setenv("BYBIT_DEMO_API_KEY", "demo-key")
    monkeypatch.delenv("BYBIT_DEMO_API_SECRET", raising=False)
    try:
        RuntimeSettings.from_env()
    except ValueError as error:
        assert "configured together" in str(error)
    else:
        raise AssertionError("partial credentials must be rejected")
