# Intraday Strategy Suite — research specification

Status: **research-only proposal engine**. This module is not connected to the
Cloudflare trading controller, does not submit orders, and must not be described
as an active trading strategy until the execution and backtest gates below pass.

## Upstream review and reuse policy

The implementation is original code. It borrows design ideas, not copied source:

- [Freqtrade](https://github.com/freqtrade/freqtrade): closed-candle signal
  separation, independent entry/exit conditions, explicit stop-loss and
  strategy-level protections. Its project is GPL-3.0; do not copy source into
  this repository without a deliberate license decision.
- [Jesse](https://github.com/jesse-ai/jesse) and
  [Jesse example strategies](https://github.com/jesse-ai/example-strategies):
  readable strategy lifecycle, multi-timeframe context and configurable
  parameters. The reviewed example repository contains a MACD/EMA trend filter;
  its example is not evidence of profitability.
- [Hummingbot](https://github.com/hummingbot/hummingbot): typed user
  configuration, explicit trading-pair and quote-budget inputs, connector
  budget checks, and separation of controllers from execution. The reviewed
  VWAP script sizes from quote volume and checks order-book budget before
  submission.
- [NautilusTrader](https://github.com/nautechsystems/nautilus_trader):
  deterministic event-driven strategy boundaries and a strong separation
  between strategy, portfolio, risk and execution.

No strategy source was copied. Check upstream licenses and notices again before
any future code reuse or distribution.

## Trading horizon

- Signal timeframe: 15-minute completed candles.
- Regime confirmation: 1-hour completed candles.
- Research proposal holding-time cap: at most 12 bars (3 hours); individual
  strategies may use a shorter cap. This is metadata only in this PR: the
  deployed Cloudflare Spot executor does not yet enforce a time-based market
  exit, so these proposals must not be enabled for unattended execution yet.
- No scalping and no multi-day swing positions in this suite.
- Spot: long entries only. Futures: long and short proposals.
- A signal is generated after candle close. Execution must occur no earlier
  than the next available market event; reference price is not a fill price.

## Strategies

1. **Trend pullback** — 1h EMA(20)/EMA(50) alignment, ADX at least 20 and DI
   direction; 15m EMA(20) pullback/reclaim and RSI momentum recovery; ATR stop
   1.5x; target 1.8R; max 12 bars.
2. **Range reversion** — only when 1h ADX is at most 18 and EMA spread is at most
   0.3%; require a 15m two-standard-deviation displacement and RSI extreme; ATR
   stop 1.25x; target 1.3R; max 8 bars.
3. **Donchian breakout** — 1h ADX at least 24 with DI direction; close beyond
   the prior 20-bar high/low by an ATR buffer and relative volume of at least
   1.5x; ATR stop 1.7x; target 2R; max 12 bars.
4. **VWAP reclaim** — 1h ADX at least 18 with DI direction; 15m rolling VWAP
   reclaim, volume at least 1.2x and RSI confirmation; ATR stop 1.4x; target
   1.5R; max 10 bars.

ADX uses Wilder smoothing. Trend and range thresholds are deliberately
separated so the mean-reversion model does not compete with trend entries in
strong directional conditions.

The fixed score is a rule-priority rank, **not** a probability of success.
When candidate strategies disagree on direction, select-one returns no signal
rather than forcing a trade.

## Risk mathematics

For account equity E, risk fraction r, entry P, ATR A, stop multiple k, contract
multiplier M, fee rate f, and slippage rate s:

- Stop distance: D = A × k.
- Planned stop: P-D for long; P+D for short.
- Target: P + D × R for long; P-D × R for short, where R is the strategy
  reward/risk multiple.
- Round stop and target to the venue tick: long stop down / target up; short
  stop up / target down. This avoids submitting invalid tick prices.
- Estimated round-trip cost per unit: C = P × M × (2f+2s).
- Effective stop distance: Deff = distance from P to the tick-rounded stop.
- Risk per unit: U = Deff × M + C.
- Effective risk fraction: reff = min(r, remaining daily-loss headroom,
  remaining drawdown headroom).
- Risk budget: B = E × reff; risk-sized quantity: Qr = B/U.
- Exposure cap: Nmax = E × m × L, where m is the maximum margin-allocation
  fraction and L is 1x for Spot or the configured leverage ceiling for Futures.
- Final quantity is the smaller of risk-sized and exposure-sized quantity,
  rounded **down** to the venue lot step. The Spot backtester additionally
  enforces the configured per-order quote budget and venue minimums.

The plan reduces risk automatically as daily-loss or drawdown headroom shrinks,
and rejects entries once either threshold is reached, after the daily trade
limit, or when the maximum number of open positions is reached.
A stop can gap, be rejected, or fail to execute; realized loss can exceed the
planned budget. Funding, liquidation, maintenance margin, borrow, spread and
market impact are not yet modeled by this module.

## Initial Demo-only risk profile to validate (not auto-enabled)

| Control | Proposed initial value |
|---|---:|
| Risk per trade | 0.25% of equity |
| Daily loss circuit breaker | 1.0% of day-start equity |
| Peak-to-current drawdown circuit breaker | 5.0% |
| Maximum open positions | 2 |
| Maximum entries per day | 4 |
| Maximum margin allocation | 25% of equity |
| Futures leverage ceiling | 2x |
| Maximum hold | 12 x 15m bars (3 hours) |

The policy rejects configurations that exceed hard ceilings of 0.5% risk per
trade, 1% daily loss, 5% drawdown, 25% margin allocation, 2x leverage, four
entries per day, two open positions, and 12 holding bars. The table values are
the proposed starting profile within those ceilings. These are not optimized
parameters and are not a promise that losses will stay within the thresholds. For production, the
independent account-level risk manager must enforce the same or stricter
limits using reconciled venue state.

## Intraday backtest model

The Spot research backtester is implemented in
`src/autotrader/intraday_backtest.py`:

- Signals are calculated only after a completed 15m bar; entries fill at the
  next 15m bar open with configurable adverse slippage and fees.
- Indicator calculations use a bounded rolling history (five slow-EMA periods,
  250 bars with current defaults) and an incremental 1h cursor, avoiding
  quadratic rescanning on 90–365 day datasets.
- Position size is recalculated from simulated equity, ATR stop distance,
  venue lot/tick steps, and the same explicit risk policy.
- Exchange-style stop and target levels are checked against each bar's OHLC.
  If both legs are touched inside one candle, the simulator assumes the stop
  traded first. Gaps through a stop are filled from the worse opening price.
- The time-stop is a market exit at the next bar open after the holding cap.
  Any remaining position is liquidated at the end of the test with costs.
- Optional volume participation limits can reject or reduce an entry; venue
  minimum quantity and minimum notional are enforced before a simulated fill.

This simulator is deliberately **Spot-only**. It does not model futures
funding, initial/maintenance margin, liquidation, contract multipliers, hedge
mode, borrow, order-book depth, queue priority, partial fills, exchange outages
or venue-specific OCO failure. It is a research approximation, not a replica
of Bybit Demo execution. Historical results must be produced from real,
chronologically aligned 15m and 1h data before any strategy is promoted.

## Running a historical Spot evaluation

The GitHub Actions workflow named **Intraday Historical Backtest** runs
automatically when the strategy/backtest code changes and can also be started
manually. Automatic runs test BTCUSDT, ETHUSDT and SOLUSDT; manual runs can
select one symbol. It downloads public Spot 15m and 1h candles (no API key),
reads the selected venue's tick/lot/minimum-order filters, rejects candle gaps,
and runs the Spot simulator.
It supports BTCUSDT, ETHUSDT, SOLUSDT, XRPUSDT and DOGEUSDT over 90, 180 or 365
days, with a per-entry quote budget of 5–25 USDT matching the Telegram Demo
setting. The JSON report includes aggregate metrics and a separate breakdown
for each strategy. The workflow is research-only and does not submit orders. The downloader tries the EEA endpoint, the official Demo REST host, and then
the global Bybit endpoints; it accepts an optional `BYBIT_API_BASE` override.
If all Bybit hosts are blocked, automatic mode falls back to Binance Spot public
market data. The report labels Binance as a research proxy, not a Bybit
execution test. Manual runs can force `bybit`, `binance` or automatic fallback.
Endpoint references: [Bybit V5 integration guide](https://bybit-exchange.github.io/docs/v5/guide),
[Bybit Demo Trading service](https://bybit-exchange.github.io/docs/v5/demo), and
[Binance Spot market-data API](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints).
The endpoint list follows the [Bybit V5 integration guide](https://bybit-exchange.github.io/docs/v5/guide)
and [Bybit EU API documentation](https://bybit-exchange.github.io/eu-docs/v3/intro).

## Required acceptance gates before enabling execution

1. Add a futures-capable, venue-specific contract model including linear and
   inverse contracts, tick/lot sizes, min/max notional, isolated/cross margin,
   maintenance margin, funding, liquidation and hedge/one-way position mode.
2. Build an event-driven multi-symbol backtester that models next-event fills,
   intrabar stop/target ordering ambiguity conservatively, fees, spread,
   slippage, funding, partial fills, gaps and rejected/cancelled orders.
3. Run chronological walk-forward tests with purging/embargo, a final untouched
   holdout, parameter-sensitivity checks, bootstrap/Monte Carlo trade
   sequencing, and benchmarks. Report net expectancy, profit factor, Sharpe,
   max drawdown and drawdown duration, exposure, turnover, sample size and
   regime breakdown.
4. Require minimum sample sizes and out-of-sample performance thresholds before
   strategy promotion. Do not optimize against the final holdout repeatedly.
5. Connect proposals through the independent fail-closed risk manager and
   exchange-side protective orders. Verify TP/SL attachment and position
   reconciliation against the exchange after every restart.
6. Only then add the strategy, market type, pair, budget, timeframe and risk
   profile to Telegram as active choices. Until then, label unavailable choices
   as research-only and reject attempts to start them.
7. Keep Demo-only execution. Live trading requires a separate explicit
   approval and a fresh safety review.

## ML boundary

There is no ML dependency here. The first strategy suite is deterministic and
auditable. ML should be added only after the baseline has reproducible
out-of-sample results: a time-series model (for example LightGBM) may rank
signals or estimate regime/volatility, but cannot change risk limits, position
size caps, stop placement rules, or bypass the independent risk manager.
Use purged walk-forward validation and an artifact/version registry; do not
train on future data or allow an LLM to decide live entries.
