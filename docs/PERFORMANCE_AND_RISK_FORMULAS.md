# Performance and Risk Formula Reference

Status: research specification, not a claim that every metric is implemented in the current engine.

This document defines the minimum accounting and risk formulas that the project should use consistently. Formula conventions must be explicit about quote currency, account currency, contract multiplier, fee schedule, funding, and whether values are gross or net.

## 1. Trade-level accounting

For a linear instrument, long position, quantity (q), entry fill (P_e), exit fill (P_x), and contract multiplier (M):

- Gross P&L: (G = q M (P_x - P_e))
- Net P&L: (N = G - F_e - F_x - C_{funding} - C_{borrow} - C_{other})
- Entry fee: (F_e = |q M P_e| f_e)
- Exit fee: (F_x = |q M P_x| f_x)

For a short position, reverse the price-difference sign: (G=qM(P_e-P_x)). In the current simulator only long positions are supported.

Use actual simulated/received fill prices in P&L. If slippage is modeled by adjusting fills, do not subtract the same slippage again as a separate cost. If the simulator instead records reference prices, then slippage cost must be calculated separately and exactly once.

For a simple percentage fee (f), the current simulator's fill-price convention is:
- Buy fill: (P_{buy}=P_{open}(1+s))
- Sell fill: (P_{sell}=P_{open}(1-s))
- Fee per fill: (F=|q P_{fill}|f)

This is a simplified proportional-slippage model. It does not model spread, market impact, partial fills, liquidity, or venue-specific fee tiers.

## 2. Equity and portfolio return

- Mark-to-market equity: (E_t = Cash_t + sum_i q_{i,t} M_i P_{i,t})
- Period return (no external cash flows): (r_t = E_t/E_{t-1}-1)
- Cumulative return: (R_{cum} = prod_{t=1}^{T}(1+r_t)-1)
- Total net profit: (NP=E_T-E_0), only when external deposits/withdrawals are absent or separately adjusted.
- Annualized compound return: (CAGR=(E_T/E_0)^{A/T}-1), where (A) is the number of periods per year and (T) is the number of observed periods.

For portfolios with external cash flows, do not use simple final-minus-initial equity as manager performance. Use subperiod time-weighted returns, or a clearly specified money-weighted return/IRR when that is the intended investor measure.

## 3. Drawdown and risk

- Running peak: (H_t = \max_{u\le t} E_u)
- Drawdown: (DD_t=E_t/H_t-1)
- Maximum drawdown (signed): (MDD=\min_t DD_t). Report as a positive loss magnitude if using (1-E_t/H_t), and label the convention.
- Period-return volatility: sample standard deviation of (r_t), with the sample/population convention stated.
- Annualized volatility: \(\sigma_{ann}=\sigma_{period}\sqrt{A}\), assuming the selected period returns and annualization convention are appropriate.
- Sharpe ratio: \(Sharpe=\sqrt{A}\,\frac{\overline{r-r_f}}{s(r-r_f)}\)
- Sortino ratio: \(Sortino=\sqrt{A}\,\frac{\overline{r-MAR}}{DD_{downside}}\), where MAR is the minimum acceptable return and downside deviation convention must be documented.
- Historical VaR at confidence level \(c\): loss quantile of the empirical return/loss distribution at the stated horizon.
- CVaR/Expected Shortfall: average loss conditional on being in the VaR tail, with tail convention stated.

Sharpe, Sortino, VaR and CVaR are estimates, not guarantees. They depend on sample length, distribution, serial correlation, and the chosen horizon.

## 4. Trade statistics and strategy expectancy

Let (W) be winning closed trades, (L) losing closed trades, (n_W,n_L) their counts, (n=n_W+n_L):

- Win rate: (p=n_W/n)
- Loss rate: (1-p), if every closed trade is classified as win or loss and breakeven trades are handled explicitly.
- Average win: \(\bar W=\sum_{i\in W}N_i/n_W\)
- Average loss magnitude: \(\bar L=-\sum_{i\in L}N_i/n_L\)
- Profit factor: \(PF=\frac{\sum_{i\in W}N_i}{|\sum_{i\in L}N_i|}\)
- Net expectancy per trade: \(Expectancy=p\bar W-(1-p)\bar L\), when wins/losses are already net of all costs.
- Break-even win rate: \(p_{BE}=\bar L/(\bar W+\bar L)\), only for fixed average win/loss magnitudes and before any omitted costs.
- Payoff ratio: \(\bar W/\bar L\)

A positive historical expectancy does not prove future profitability. Include costs in each trade, count a complete round trip consistently, and separately report open/unrealized P&L.

## 5. Risk-based position sizing

For account equity (E), risk fraction \(\rho\), entry price (P_e), stop price (P_s), contract multiplier (M), and estimated per-unit round-trip costs (c_u):

- Risk budget: \(B=E\rho\)
- Estimated risk per unit: \(R_u=|P_e-P_s|M+c_u\)
- Risk-sized quantity: \(q=\lfloor B/R_u\rfloor_{lot\ step}\)

Then cap quantity by cash, margin, leverage, maximum notional, liquidity, concentration, and venue constraints. If stop execution can gap, realized loss can exceed the planned risk budget. A stop order is not a guaranteed maximum-loss contract.

## 6. Required evaluation protocol

A strategy must not be approved solely because one backtest has positive net profit. Evaluate:
1. Chronological train/validation/test partitions; never randomly shuffle time series.
2. Walk-forward or rolling out-of-sample evaluation, with all tuning confined to training/validation data.
3. Commission, spread, slippage, funding/borrow, and realistic fill assumptions.
4. Stress tests: gaps, delayed/missed fills, volatility spikes, fee increases, liquidity reduction, data gaps, and exchange downtime.
5. Benchmark comparison, trade count, exposure, turnover, drawdown depth/duration, and sensitivity to parameter changes.
6. Paper trading with live market data and no real-money orders before any separately approved live phase.

A 70/30 split is a possible initial protocol, not a universal statistical guarantee. The split must be chronological, and repeated parameter tuning against the test segment invalidates it.

## 7. Current implementation gap

The current Python engine is a minimal single-symbol, long-only simulator. It records next-bar-open fills, proportional fee/slippage assumptions, FIFO lots, equity at bar closes, net closed-lot P&L, return, drawdown, win rate and profit factor.

It does **not** yet implement portfolio-level sizing, stops, funding/borrow, spread/market impact, multi-currency conversion, external cash-flow adjusted performance, Sharpe/Sortino/VaR/CVaR, walk-forward orchestration, or paper trading. These must be added and tested before the engine can be described as a complete risk/performance system.

## Sources

- QuantConnect Glossary — equity, drawdown and expectancy definitions: https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/glossary
- QuantConnect Backtest Results — equity, fees, holdings, net profit and return: https://www.quantconnect.com/docs/v2/cloud-platform/backtesting/results
- QuantConnect Backtest Statistics — profit factor, Sharpe, Sortino, win/loss rate, expectancy, trade P&L and fees: https://www.quantconnect.com/docs/v2/cloud-platform/api-reference/backtest-management/read-backtest/backtest-statistics
- CME Group, Proper Position Size — position size from stop distance and acceptable account risk: https://www.cmegroup.com/education/courses/trade-and-risk-management/proper-position-size
- CFA Institute, The Performance of the 60/40 Portfolio — geometric return, volatility, Sharpe ratio, cumulative return and maximum drawdown: https://rpc.cfainstitute.org/sites/default/files/docs/research-reports/monash-report-1_performance-of-the-6040_online.pdf
- CFA Institute, Guidance Statement on Calculation Methodology — time-weighted returns and Modified Dietz treatment of external cash flows: https://www.gipsstandards.org/wp-content/uploads/2021/03/gips-handbook-3rd-edition.pdf
