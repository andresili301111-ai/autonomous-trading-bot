# Research engine runbook

## Local setup

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```

## Operating boundaries

- Use historical data only until data provenance and quality checks are approved.
- Supply risk limits explicitly for every risk-manager instance.
- Never put exchange secrets in source control, tests, logs, or issue comments.
- Do not grant withdrawal permissions to any future API key.
- This repository currently has no broker adapter and cannot submit live orders.
- Do not treat a positive backtest, Sharpe ratio, or VaR estimate as a profit
  guarantee or as authorization to trade.

## Incident response for a future paper/live adapter

1. Stop new entries; allow only verified position reductions.
2. Revoke the affected API key at the venue if compromise is suspected.
3. Reconcile open orders, fills, balances, and positions from authoritative
   venue records before resuming.
4. Preserve logs and the exact code/config/data versions for investigation.
5. Require explicit human approval before re-enabling any execution path.
