# Engine foundation increment (PR #42)

## Added in this branch

- `AsyncTaskQueue`: bounded asyncio worker pool, backpressure, graceful shutdown, task result and exception propagation.
- `AsyncCCXTMarketDataProvider`: async CCXT REST market discovery, ticker and OHLCV retrieval. It exposes `watch_ohlcv` only when the selected CCXT exchange object provides that method.
- `MarketUniverseScanner`: discovers active Spot/Swap/Futures markets and filters by quote currency, quote volume, spread and availability of bid/ask.
- `ExchangeRegistry`: registers multiple exchange/market adapters and fetches multiple timeframes concurrently.
- `PortfolioBook`: in-memory order and position ledger with account-scoped identities, partial fills, fill de-duplication, explicit derivative `position_side`/`reduce_only` semantics, and a Spot inventory guard. Derivative closes cannot overrun a leg; reversal is an explicit close followed by opening the opposite leg.
- Unit tests for the new modules and `pytest-asyncio` in the development extra.
- `THIRD_PARTY_COMPONENTS.md`: source/license notes and restrictions for upstream reuse.

## Important boundaries

This increment is a foundation, not a production trading engine. It does not yet include authenticated Demo adapters, private account/user streams, exchange order placement/cancellation, durable queue semantics, transactionally persisted fill ingestion, or restart reconciliation. The portfolio book is in-memory and must not be used as the authoritative account ledger.

Standard CCXT supports REST. WebSocket support depends on the selected exchange object exposing CCXT Pro `watch_*` methods; the standard open-source CCXT package must not be described as providing universal WebSocket support. Venue-specific public/private streams and Demo endpoint coverage still require contract tests.

The scanner's market metadata and ticker-derived liquidity/spread values are advisory filters. `require_bid_ask` checks ticker bid/ask fields only; it does not fetch order-book depth. Exchange market limits and precision must be revalidated at order authorization time. No orders are routed by this branch, and Live mode remains absent.

## Validation state

The PR is draft. GitHub Actions has not reported pull-request workflow runs for its current head yet. The code has not been executed in a local test environment as part of this change.
