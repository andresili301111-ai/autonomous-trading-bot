"""Small guardrail tests for the Bybit Demo Futures profile."""
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "freqtrade" / "config.demo.json"
COMPOSE_PATH = ROOT / "freqtrade" / "docker-compose.yml"
DOCKERFILE_PATH = ROOT / "freqtrade" / "Dockerfile"
ENV_EXAMPLE_PATH = ROOT / ".env.example"
STRATEGY_PATH = ROOT / "freqtrade" / "user_data" / "strategies" / "IntradayTrendRegime.py"
RUNNER_PATH = ROOT / "scripts" / "mac" / "run-futures-demo.sh"
LEGACY_RUNNER_PATH = ROOT / "scripts" / "mac" / "run-demo.sh"


def test_profile_is_bybit_demo_usdt_futures_only():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    assert config["dry_run"] is False
    assert config["trading_mode"] == "futures"
    assert config["margin_mode"] == "isolated"
    assert config["timeframe"] == "15m"
    assert config["max_open_trades"] == 1
    assert config["stake_currency"] == "USDT"
    assert config["stake_amount"] == 10
    assert config["exchange"]["name"] == "bybit"
    assert config["exchange"]["demo_trading"] is True
    assert config["exchange"]["pair_whitelist"] == []
    assert config["order_types"]["stoploss_on_exchange"] is True
    assert config["order_types"]["stoploss"] == "market"
    assert config["telegram"]["enabled"] is False
    assert config["api_server"]["enabled"] is False
    assert len(config["protections"]) == 1
    assert config["protections"][0]["method"] == "CooldownPeriod"
    assert config["pairlists"][0]["number_assets"] == 20


def test_strategy_is_small_intraday_ema_crossover():
    source = STRATEGY_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(STRATEGY_PATH))
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    assert [node.name for node in classes] == ["IntradayEma"]
    assert 'timeframe = "15m"' in source
    assert "can_short = True" in source
    assert "timeperiod=20" in source
    assert "timeperiod=50" in source
    assert "timeperiod=14" in source
    assert "ADX" not in source
    assert "ATR" not in source


def test_neon_b2_and_telegram_integrations_are_preserved():
    env = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
    compose = COMPOSE_PATH.read_text(encoding="utf-8")
    assert "DATABASE_URL=" in env
    assert "MIGRATION_DATABASE_URL=" in env
    assert "B2_ENDPOINT=" in env
    assert "B2_BUCKET=" in env
    assert "B2_KEY_ID=" in env
    assert "B2_APPLICATION_KEY=" in env
    assert "TELEGRAM_BOT_TOKEN=" in env
    assert "TELEGRAM_WEBHOOK_SECRET=" in env
    assert "FREQTRADE__DB_URL" in compose
    assert "MIGRATION_DATABASE_URL" in compose
    assert "IntradayEma" in compose
    assert "IntradayTrendRegime" not in compose
    assert "psycopg[binary]" in DOCKERFILE_PATH.read_text(encoding="utf-8")


def test_launcher_requires_explicit_demo_account_confirmation():
    launcher = RUNNER_PATH.read_text(encoding="utf-8")
    legacy = LEGACY_RUNNER_PATH.read_text(encoding="utf-8")
    assert "BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true" in launcher
    assert "docker compose" in launcher
    assert "run-futures-demo.sh" in legacy
