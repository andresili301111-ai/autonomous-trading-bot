# Performance and Risk Formula Reference

Status: reference specification. The engine implements only the items explicitly
listed in README.md and docs/RISK_ARCHITECTURE.md. These equations do not
guarantee profitability.

All values must use a consistent account/cost currency. For derivatives,
include the contract multiplier. Keep gross and net results distinct.

## 1. Trade accounting

For a linear long position with quantity q, multiplier M, entry fill P_entry,
and exit fill P_exit:

- Gross P&L = q * M * (P_exit - P_entry)
- Net P&L = Gross P&L - Entry fee - Exit fee - Funding - Borrow - Other costs
- Entry fee = abs(q * M * P_entry) * entry_fee_rate
- Exit fee = abs(q * M * P_exit) * exit_fee_rate

For a short position, gross P&L = q * M * (P_entry - P_exit). The current
backtester supports long positions only.

Use actual simulated fill prices. If slippage is already represented by adverse
fill prices, do not subtract the same slippage a second time.

Current simplified fill model:
- Buy fill = bar open * (1 + slippage rate)
- Sell fill = bar open * (1 - slippage rate)
- Fee = abs(quantity * multiplier * fill price) * fee rate

This is not a spread, market-impact, liquidity, or partial-fill model.

## 2. Equity and returns

- Equity(t) = Cash(t) + sum(position quantity * multiplier * mark price)
- Period return(t) = Equity(t) / Equity(t-1) - 1
- Cumulative return = product(1 + period return) - 1
- Net profit = Final equity - Initial equity, only without external cash flows.
- CAGR = (Final equity / Initial equity)^(periods per year / periods) - 1.

With external deposits/withdrawals, use a clearly specified time-weighted or
money-weighted return method; simple final-minus-initial equity is not enough.

## 3. Drawdown and return risk

- Running peak(t) = max(Equity(0..t))
- Drawdown(t) = Equity(t) / Running peak(t) - 1
- Maximum drawdown magnitude = max(1 - Equity(t) / Running peak(t)).
- Period volatility = sample standard deviation of period returns.
- Annualized volatility = Period volatility * sqrt(periods per year).
- Sharpe = sqrt(periods per year) * mean(period return - risk-free return)
  / sample standard deviation(period return - risk-free return).
- Sortino = sqrt(periods per year) * mean(period return - MAR)
  / downside deviation relative to MAR.
- Historical VaR = non-negative loss magnitude at the selected lower-tail
  empirical return quantile and horizon.
- Historical CVaR = average loss magnitude in that empirical tail.

The implementation uses nearest-rank empirical VaR and averages observations
at or below the selected quantile for CVaR. It reports ratios as undefined
(None) when the required denominator is zero. State horizon and confidence
when interpreting the result.

## 4. Trade statistics and expectancy

- Win rate = winning closed trades / (winning + losing closed trades).
- Breakeven trades are reported separately and excluded from that denominator.
- Average win = sum(net P&L of winners) / number of winners.
- Average loss magnitude = abs(sum(net P&L of losers)) / number of losers.
- Profit factor = gross winning net P&L / abs(gross losing net P&L).
- Expectancy = win rate * average win - loss rate * average loss magnitude.
- Break-even win rate = average loss magnitude / (average win + average loss magnitude).
- Payoff ratio = average win / average loss magnitude.

All trade P&L inputs must include the same costs exactly once. Open positions
must be reported separately from closed trades.

## 5. Risk-based position sizing

- Risk budget = Account equity * risk fraction.
- Estimated risk per unit = abs(entry price - stop price) * multiplier
  + estimated round-trip costs per unit.
- Raw quantity = Risk budget / Estimated risk per unit.
- Final quantity = floor(raw quantity / lot step) * lot step.

Then apply venue cash, margin, leverage, notional, liquidity, concentration,
price/quantity precision, and instrument constraints. A stop may gap or fail
to execute; realized loss can exceed the planned risk budget.

## 6. Evaluation protocol

1. Split time series chronologically into train, validation, and test periods.
2. Keep parameter tuning inside train/validation; never repeatedly tune on test.
3. Use walk-forward/rolling out-of-sample evaluation.
4. Include commissions, spread, slippage, funding/borrow, and realistic fills.
5. Stress gaps, delayed/missed fills, volatility spikes, fee increases,
   liquidity reduction, data gaps, and exchange downtime.
6. Compare benchmarks and report trade count, exposure, turnover, drawdown
   depth/duration, and parameter sensitivity.
7. Run paper trading for at least two weeks before any separately approved
   real-money phase.

A 70/30 chronological split can be an initial experiment, not a guarantee.
Positive backtest results, Sharpe, VaR, or CVaR do not prove future profitability.

## 7. Implemented versus deferred

Implemented in this increment:
- Explicit long-only pre-trade notional, daily-loss, drawdown, and open-position
  checks (callable RiskManager; not yet wired into BacktestEngine).
- Stop-distance position sizing with explicit multiplier, costs, and lot step.
- Return-series annualized volatility, Sharpe, Sortino, historical VaR/CVaR,
  and maximum drawdown.
- Breakeven trade classification and trade expectancy statistics.

Still deferred: multi-symbol portfolio accounting, partial fills, market impact,
funding/borrow, corporate actions, exchange calendars, intrabar fills, margin,
multi-currency conversion, external cash-flow adjusted returns, CAGR
calculation, walk-forward orchestration, paper trading, broker integration,
and durable key revocation.

## Sources

- QuantConnect Glossary: https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/glossary
- QuantConnect Backtest Results: https://www.quantconnect.com/docs/v2/cloud-platform/backtesting/results
- QuantConnect Backtest Statistics: https://www.quantconnect.com/docs/v2/cloud-platform/api-reference/backtest-management/read-backtest/backtest-statistics
- CME Group, Proper Position Size: https://www.cmegroup.com/education/courses/trade-and-risk-management/proper-position-size
- CFA Institute, 60/40 Portfolio Performance: https://rpc.cfainstitute.org/sites/default/files/docs/research-reports/monash-report-1_performance-of-the-6040_online.pdf
- GIPS Handbook: https://www.gipsstandards.org/wp-content/uploads/2021/03/gips-handbook-3rd-edition.pdf
