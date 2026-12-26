# Architecture

## Current research core

- `contracts.py`: timezone-aware OHLCV bars, proposed strategy intents, and
  engine/data protocols.
- `data.py`: CSV historical data adapter.
- `strategies.py`: example moving-average research strategy only.
- `backtest.py`: deterministic single-symbol, long-only simulator with
  next-bar-open fills, optional bar-volume participation cap, FIFO accounting,
  and performance metrics. Unfilled orders at the end of a run are returned explicitly.
- `risk.py`: explicit-input pre-trade risk checks and stop-distance sizing.
- `analytics.py`: Decimal return-series risk metrics.
- `walk_forward.py`: chronological rolling/anchored train/validation/test window splits.

## Execution boundaries

Strategy intents are proposals, not orders. The current backtester simulates
fills from OHLCV bars; its optional participation cap is not a full market
microstructure model. The risk manager is callable separately and is not yet
wired into the simulator. No broker adapter, API-key management, paper account,
or live order routing exists.

## Design constraints

- Keep strategy generation deterministic and separate from any LLM.
- Do not infer strategy parameters or risk limits.
- Keep research/backtest/paper/live as separate lifecycle stages.
- Require explicit instrument, currency, multiplier, fees, precision, and
  venue constraints before venue-specific execution support.
- Require tests and documented evidence before describing a feature as ready.
