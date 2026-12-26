# Research Log

## 2026-12-26 — Risk, position sizing, and performance analytics

Scope: add a deterministic, venue-neutral pre-trade risk layer and Decimal
return-series analytics. No strategy parameters or broker permissions are
inferred.

### Upstream mechanisms reviewed

1. NautilusTrader — current execution, positions, and portfolio documentation.
   Retained: separate risk validation from portfolio accounting; aggregate
   position P&L from fills; keep realized/unrealized P&L and commissions explicit.
   Not copied: the Rust runtime, margin/account model, or live execution stack.
   Sources: https://nautilustrader.io/docs/latest/concepts/execution/
   https://nautilustrader.io/docs/latest/concepts/positions/
   https://nautilustrader.io/docs/latest/concepts/portfolio/

2. VeighNa (vn.py) — repository and documented event/main-engine structure.
   Retained: explicit component/gateway registration as a future integration
   boundary. Not copied: exchange gateways, GUI, or broker-specific execution.
   Source: https://github.com/vnpy/vnpy

3. QuantConnect LEAN — modular research/backtest/live lifecycle and portfolio
   accounting capability overview. Retained: keep research and backtest
   evaluation separate from any future live deployment. Not copied: the C#
   runtime or cloud execution platform.
   Source: https://www.lean.io/

### Design decisions

- Risk limits are mandatory constructor inputs; no risk fraction or account
  limit is silently selected.
- Pre-trade checks are a standalone component until the engine can supply
  authoritative portfolio/account snapshots.
- Loss/drawdown threshold transitions to REDUCING: only exposure-reducing SELL
  intents are accepted. Non-positive equity transitions to HALTED.
- Position sizing requires explicit equity, stop, multiplier, costs, and lot
  step; it rounds down. Stop gaps can exceed the estimate.
- Analytics consume chronological equity values and use Decimal arithmetic.
  Historical VaR/CVaR are empirical estimates, not loss guarantees.
- Breakeven trades are counted separately and excluded from the win-rate
  denominator; profit factor is undefined when there are no losing trades.
- No strategy, venue, leverage, instrument, or risk thresholds are selected.

### Verification status

Implementation is on branch `feature/risk-accounting-controls`. GitHub Actions
must pass on the PR head before merge. Until then, this work is not verified.
