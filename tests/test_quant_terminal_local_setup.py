import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "quant-terminal-pro"


def test_dashboard_defaults_are_non_trading_and_credential_free():
    config = json.loads((DASHBOARD / "dashboard_config.json").read_text())

    assert config["api"]["token"] == ""
    assert config["api"]["token_env"] == "QTP_API_TOKEN"
    assert config["okx"]["enabled"] is False
    assert config["binance"]["enabled"] is False
    assert config["bybit"]["enabled"] is False
    assert config["alpaca"]["enabled"] is False
    assert config["phase2"]["manual_actions_enabled"] is False


def test_local_launcher_binds_only_to_loopback_by_default():
    launcher = (DASHBOARD / "run_local.sh").read_text()
    app_source = (DASHBOARD / "app.py").read_text()

    assert 'export QTP_HOST="127.0.0.1"' in launcher
    assert 'os.environ.get("QTP_HOST", "127.0.0.1")' in app_source
    assert 'os.environ.get("QTP_PORT", CONFIG.get("port", 8050))' in app_source


def test_local_run_documentation_does_not_claim_remote_hosting():
    guide = (DASHBOARD / "LOCAL_RUN.md").read_text()

    assert "does not create a" in guide
    assert "not remotely accessible" in guide
