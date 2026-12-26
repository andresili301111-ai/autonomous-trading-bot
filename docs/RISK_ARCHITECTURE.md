# Risk and accounting architecture

## Scope

This increment adds deterministic, venue-neutral pre-trade checks, stop-distance
position sizing, return-series analytics, volume-limited simulated partial
fills, and chronological walk-forward window generation. It does not enable
shorting, leverage, broker routing, or live orders. All monetary values are
assumed to be in one account currency and all multipliers/cost estimates must
be supplied by the caller.

## Components and data flow

1. A strategy emits an `OrderIntent`; it is still only a proposal.
2. The caller supplies a current `RiskSnapshot` and explicit `RiskLimits`.
3. `RiskManager.evaluate` checks loss/drawdown state, order notional,
   resulting position notional, open-position count, and long-only reductions.
4. Only an approved intent may be passed to a simulator/execution adapter.
5. The backtest engine fills intents no earlier than the next bar open. When
   `max_participation_rate` is set, fills are capped by bar volume and
   volume-limited remainder carries forward deterministically; cash-limited
   remainder is not left as a live order. End-of-run pending intents are returned.
6. The backtest equity curve is passed to `calculate_return_risk_metrics`
   for volatility, Sharpe, Sortino, historical VaR/CVaR, and drawdown.
7. `size_position_by_stop` computes a risk-budget quantity rounded down to
   the supplied lot step. It does not guarantee a maximum realized loss.
8. `walk_forward_splits` yields rolling or anchored chronological train/validation/test
   windows. It does not train models or optimize strategy parameters.

## Trading state policy

- ACTIVE: new long exposure may be approved if all configured limits pass.
- REDUCING: daily-loss or drawdown threshold reached; only a SELL that does
  not exceed the current long quantity is allowed.
- HALTED: equity is non-positive; all new intents are rejected.

The first version does not persist state across process restarts. A production
risk service must persist and reconcile account state before enabling execution.

## Explicit assumptions and non-goals

- Limits are mandatory configuration, not hidden defaults.
- The first version supports a single account currency and long-only exposure.
- Contract multiplier, mark price, fee/slippage estimates, lot step, and stop
  are explicit inputs. There is no assumed venue precision or margin model.
- Bar-volume participation is a coarse deterministic cap, not an order-book
  simulation. It does not model queue priority, hidden liquidity, or impact.
- A stop can gap or fail to execute. The risk budget is an estimate.
- VaR/CVaR are historical estimates and are not tail-loss guarantees.
- Risk checks are deterministic and contain no LLM or strategy mutation.

## Deferred integrations

Market impact, funding/borrow, corporate actions, exchange calendars, intrabar
order execution, multi-symbol portfolio netting, margin, multi-currency
conversion, durable idempotency, broker-key revocation, complete walk-forward
optimization/reporting, and paper trading require additional domain contracts
and/or venue specifications. They are not represented as implemented here.

## Upstream design review

- NautilusTrader: separate RiskEngine and Portfolio responsibilities; position
  accounting aggregates fill-level realized/unrealized P&L and commissions.
- VeighNa: event/main-engine composition and explicit gateway registration;
  no gateway code is imported here.
- QuantConnect LEAN: separate research, backtest, optimization, and live
  lifecycle stages; no live deployment is added here.

References:
- https://nautilustrader.io/docs/latest/concepts/execution/
- https://nautilustrader.io/docs/latest/concepts/positions/
- https://nautilustrader.io/docs/latest/concepts/portfolio/
- https://github.com/vnpy/vnpy
- https://www.lean.io/
