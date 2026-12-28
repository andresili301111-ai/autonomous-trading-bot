"""Static guardrails for the isolated Freqtrade Bybit Futures Demo profile."""
import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "freqtrade" / "config.demo.json"
STRATEGY_PATH = (
    ROOT / "freqtrade" / "user_data" / "strategies" / "IntradayTrendRegime.py"
)
RUNNER_PATH = ROOT / "scripts" / "mac" / "run-futures-demo.sh"
LEGACY_RUNNER_PATH = ROOT / "scripts" / "mac" / "run-demo.sh"


def test_freqtrade_profile_is_bybit_demo_linear_futures_only():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    assert config["dry_run"] is False
    assert config["trading_mode"] == "futures"
    assert config["margin_mode"] == "isolated"
    assert config["timeframe"] == "15m"
    assert config["max_open_trades"] == 1
    assert config["stake_currency"] == "USDT"
    assert config["stake_amount"] == 10

    exchange = config["exchange"]
    assert exchange["name"] == "bybit"
    assert exchange["demo_trading"] is True
    assert exchange["pair_whitelist"] == []

    order_types = config["order_types"]
    assert order_types["stoploss_on_exchange"] is True
    assert order_types["stoploss"] == "market"
    assert order_types["stoploss_price_type"] == "mark"

    assert config["telegram"]["enabled"] is False
    assert config["api_server"]["enabled"] is False


def test_strategy_is_valid_python_and_intraday_futures_only():
    source = STRATEGY_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(STRATEGY_PATH))
    class_names = {
        node.name for node in tree.body if isinstance(node, ast.ClassDef)
    }

    assert "IntradayTrendRegime" in class_names
    assert 'timeframe = "15m"' in source
    assert "can_short = True" in source
    assert 'informative("1h")' in source
    assert "timedelta(hours=3)" in source
    assert "return 1.0" in source


def test_futures_profile_has_global_entry_protections():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    protections = {item["method"]: item for item in config["protections"]}

    assert {"CooldownPeriod", "StoplossGuard", "MaxDrawdown"} <= protections.keys()
    assert protections["MaxDrawdown"]["max_allowed_drawdown"] == 0.01
    assert protections["MaxDrawdown"]["lookback_period_candles"] == 96


def test_mac_launcher_requires_explicit_demo_account_confirmation():
    launcher = RUNNER_PATH.read_text(encoding="utf-8")
    legacy = LEGACY_RUNNER_PATH.read_text(encoding="utf-8")

    assert "BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true" in launcher
    assert "docker compose" in launcher
    assert "run-futures-demo.sh" in legacy
