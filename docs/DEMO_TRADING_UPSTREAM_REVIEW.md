# Demo trading runtime review

This review checks three active open-source trading projects for architecture patterns relevant to the Mac-hosted Demo runtime. It records design mechanisms, not copied strategy code.

## Freqtrade

Repository: https://github.com/freqtrade/freqtrade

Useful mechanisms:
- Strategy code expresses entry/exit signals separately from exchange execution.
- Backtesting and live/Demo execution use a shared strategy interface, which makes it easier to test signal logic before enabling venue actions.
- Exchange-specific behavior is kept behind exchange interfaces and configuration.

Applied here:
- Keep EMA/RSI/ATR calculations in a deterministic strategy module.
- Treat its output as a proposal only; never let strategy code submit orders directly.
- Test the signal independently from the Demo execution adapter.

## Hummingbot

Repository: https://github.com/hummingbot/hummingbot

Useful mechanisms:
- Exchange connectors normalize venue APIs and trading rules.
- Execution is modeled as a lifecycle with order tracking rather than a one-off API call.
- Market metadata and order constraints are checked before submission.

Applied here:
- Preserve CCXT/Bybit behind the exchange adapter.
- Route proposals through the independent risk gate and order-constraint validation.
- Persist order/fill events and reconcile venue state before restarting submissions.

## OctoBot

Repository: https://github.com/Drakkar-Software/OctoBot

Useful mechanisms:
- Modular trading components keep strategy, exchange connectivity, and user-facing control separate.
- Trading modes and configuration boundaries help prevent one operating mode from silently becoming another.
- Strategies remain replaceable without rewriting the exchange connector.

Applied here:
- Keep Telegram/control-plane work separate from the Mac execution process.
- Keep this runtime Demo-only and fail closed on missing credentials, stale market data, incomplete reconciliation, or missing exchange-side protection.
- Keep future ML as a proposal/parameter component; it cannot change the independent risk limits.

## Scope of the current implementation

The current runtime is deliberately narrower than the broader product roadmap:
- Bybit Demo Spot only.
- BTC/USDT allowlist by default.
- Long-only; one open position.
- Maximum entry notional: 10 USDT.
- EMA20/EMA50 crossover, RSI14 filter, ATR14 stop distance.
- IOC limit entry with exchange-attached stop-loss and take-profit.
- No Live Trading, Futures, options, multi-exchange routing, or ML-controlled strategy changes.

This is a Demo execution validation increment, not a claim of profitability or production readiness.
