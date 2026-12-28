# Autonomous Trading Engine runbook

## Mac Demo Trading (Bybit Spot only)

The Mac is the execution host. The runtime is restricted to Bybit Demo Spot,
BTC/USDT by default, one open position, and a maximum entry notional of 10 USDT.
The deterministic strategy is EMA20/EMA50 crossover with RSI14 confirmation;
entry protection uses exchange-attached 1.5 ATR stop-loss and 2R take-profit.
This is a starter strategy for Demo validation, not a validated profitable
strategy. It does not use an LLM to make trading decisions.

1. Install Python 3.12 for Intel macOS. The runner deliberately pins this
   version rather than using an arbitrary existing Python environment.
2. Copy `.env.example` to `.env` and fill in the Neon pooled URL, direct
   `MIGRATION_DATABASE_URL`, B2 credentials, a random `ENGINE_API_TOKEN`,
   and **Bybit Demo** API key/secret.
3. Use a dedicated, clean Bybit Demo Spot account: no manual open orders and
   no pre-existing non-USDT inventory. Recovery rejects balances or orders it
   cannot explain from the bot's durable records.
4. The Bybit key must belong to the Demo Trading account, have Spot
   trading/read permissions, and have no withdrawal or transfer permissions.
5. From the repository root run:

   ```bash
   bash scripts/mac/run-demo.sh
   ```

6. Leave the Mac awake and connected to the internet. The process must remain
   running; closing the terminal or sleeping the Mac stops trading.
7. Confirm the startup logs show Demo mode and READY. Confirm the first entry
   and both exchange-side TP/SL legs in Bybit Demo order history before treating
   the setup as operational.

The script binds the runtime to 127.0.0.1:8765. It does not expose the engine
to the public internet. The engine is fail-closed: missing credentials, stale
B2 market universe, reconciliation mismatch, unsupported TP/SL capability,
unknown order outcome, incomplete per-order fill history, missing TP/SL legs,
or API/persistence error prevents new entries.

## Boundaries

- This runner does not enable Live Trading and does not fall back to simulated
  or paper orders.
- Current execution support is Bybit Demo Spot only; no Futures, options, or
  multi-exchange routing.
- The 10 USDT value is a maximum order notional, not a guaranteed spend or
  guaranteed fill. IOC limit orders may be partially filled or canceled.
- Attached TP/SL support is validated by CCXT capability metadata at runtime.
  If Bybit/CCXT does not confirm it for the selected symbol, the entry is
  rejected rather than sent unprotected.
- Keep exchange secrets only in the ignored local `.env`. Never commit them.
- Backtests and indicator signals do not guarantee profitability.
- Before resuming after an incident, reconcile venue orders, fills, balances,
  and positions against durable Neon records.

## Development checks

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```
