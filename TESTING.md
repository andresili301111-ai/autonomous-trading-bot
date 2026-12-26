# Testing strategy

## Required automated checks

Run from the repository root:

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```

Tests cover:
- Domain validation rejects non-finite numeric values.
- Position sizing uses explicit risk inputs and rounds down to lot step.
- Risk checks reject order/position notional breaches and new entries after
  daily-loss or drawdown limits.
- REDUCING mode permits only reductions that cannot create a short position.
- Analytics handle constant returns, insufficient observations, loss tails,
  and invalid equity series.
- Backtest determinism, next-bar fills, fee/slippage accounting, FIFO partial
  closes, breakeven classification, volume-limited partial fills, and explicit
  reporting/cancellation of pending orders.
- Walk-forward splits remain chronological for rolling and anchored windows.

## Manual acceptance gates before paper trading

- Reconcile trade-level P&L to cash and equity independently.
- Verify fees, spread, slippage, funding, borrow, contract multiplier,
  settlement currency, and lot/price increments for the chosen venue.
- Run chronological out-of-sample and walk-forward tests with no test-set
  tuning.
- Stress gaps, rejected/delayed fills, liquidity reduction, fee increases,
  data gaps, and exchange downtime.
- Test timeout/retry behavior, idempotency, and credential revocation when a
  future external adapter exists.
- Run paper trading for at least two weeks and compare simulated fills with
  venue observations. No real-money order routing is enabled by this project.
