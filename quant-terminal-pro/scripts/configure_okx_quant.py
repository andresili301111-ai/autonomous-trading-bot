#!/usr/bin/env python3
"""Configure Quantum Terminal Pro Dashboard for a local OKX Quant bot.

This script is intentionally boring and safe:
- it only edits dashboard_config.json;
- it creates missing JSON/JSONL state files in the bot directory;
- it disables the demo Binance/Bybit/Alpaca profiles so the dashboard reads
  the real OKX Quant files immediately.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Config not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _ensure_file(path: Path, default: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(default, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        default="/home/ubuntu/quant/dashboard/dashboard_config.json",
        help="Path to dashboard_config.json",
    )
    parser.add_argument(
        "--bot-root",
        default="/home/ubuntu/quant",
        help="Directory where the OKX Quant bot writes state files",
    )
    parser.add_argument(
        "--symbols",
        default="BTC/USDT:USDT,ETH/USDT:USDT,SOL/USDT:USDT,BNB/USDT:USDT",
        help="Comma-separated OKX symbols",
    )
    args = parser.parse_args()

    config_path = Path(args.config).expanduser()
    bot_root = Path(args.bot_root).expanduser()

    cfg = _load_json(config_path)
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]

    okx = cfg.setdefault("okx", {})
    okx.update(
        {
            "enabled": True,
            "label": "OKX · Perpetual Futures",
            "exchange_id": "okx",
            "default_type": "swap",
            "sandbox_mode": False,
            "positions_state_file": str(bot_root / "positions_state.json"),
            "manual_actions_file": str(bot_root / "manual_actions.jsonl"),
            "orders_state_file": str(bot_root / "orders_state.json"),
            "decision_state_file": str(bot_root / "decision_state.json"),
            "trade_events_file": str(bot_root / "trade_events.jsonl"),
            "symbols": symbols,
            "action_capabilities": [
                "close_100",
                "close_25",
                "close_50",
                "close_75",
                "move_sl",
                "move_tp",
                "break_even",
                "emergency_close",
            ],
        }
    )

    for market_key in ("binance", "bybit", "alpaca"):
        if isinstance(cfg.get(market_key), dict):
            cfg[market_key]["enabled"] = False

    phase2 = cfg.setdefault("phase2", {})
    phase2["trade_manager_enabled"] = True
    phase2["manual_actions_enabled"] = True
    phase2["manual_actions_file"] = str(bot_root / "manual_actions.jsonl")

    _ensure_file(bot_root / "positions_state.json", '{"positions":[]}\n')
    _ensure_file(bot_root / "orders_state.json", '{"orders":[]}\n')
    _ensure_file(bot_root / "decision_state.json", "{}\n")
    _ensure_file(bot_root / "manual_actions.jsonl", "")
    _ensure_file(bot_root / "trade_events.jsonl", "")

    backup = config_path.with_suffix(config_path.suffix + ".bak")
    backup.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    config_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    print("OKX Quant config ready")
    print(f"Config : {config_path}")
    print(f"Backup : {backup}")
    print(f"Bot dir: {bot_root}")


if __name__ == "__main__":
    main()
