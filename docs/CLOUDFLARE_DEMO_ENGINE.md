# Cloudflare Bybit Demo execution runtime

## Components

1. The private PWA authenticates the owner and stores the Bybit Demo keypair encrypted with AES-256-GCM in D1.
2. The TypeScript Worker routes authenticated Start/Stop/status/journal/cancel/reconcile requests.
3. A per-owner SQLite Durable Object (`BotController`) schedules a one-minute alarm, owns the order/fill/event journal, and survives Worker restarts.
4. The Python Worker is invoked over a private Service Binding/RPC. It receives only candle, market metadata and account snapshots; it never receives API keys and cannot call the exchange.
5. The TypeScript Worker signs requests with WebCrypto and sends them only to `https://api-demo.bybit.com`.

## Current strategy

- One Spot symbol at a time, USDT-quoted; default BTCUSDT.
- 1-minute closed candles, SMA(5)/SMA(20) bullish crossover for entries.
- Entries are Spot Limit IOC orders sized from the executable best ask, not the last-traded price. The ask must be within 0.25% of the latest traded price.
- Exchange-side paired Take Profit / Stop Loss OCO is attached to the entry: 2% stop-loss and 4% take-profit measured from the executable entry ask.
- A bearish SMA crossover does not issue an unprotected market sell. The open position is exited by the exchange-managed OCO bracket. The next entry is blocked until OCO child orders and actual fills reconcile.
- No Futures, leverage, shorting, Live account or cross-exchange routing.

## Hard risk limits

| Control | Limit |
| --- | ---: |
| Per-order notional | 25 USDT maximum |
| User-selected per-order budget | 5–25 USDT |
| Per-position notional | 100 USDT |
| Gross non-cash exposure | 250 USDT |
| Order size / equity | 20% maximum |
| Daily loss | 3% |
| Peak-to-current drawdown | 10% |
| Stop loss | 2% |
| Take profit | 4% |

Limits are operator-owned in the Python engine. UI configuration can lower the order budget but cannot raise these caps. The engine is long-only and sells only through the attached OCO bracket.

## Order idempotency and recovery

- Before submitting, the Durable Object persists a unique client order ID derived from symbol and closed candle timestamp.
- A network timeout after submission creates an `unknown` state and safety hold. The Worker queries realtime/history by the same client order ID; it never blindly retries with a new ID.
- Parent order states and executions are reconciled. Execution records are deduplicated by `execId`.
- Attached TP/SL child order IDs are discovered and stored. If the OCO pair cannot be confirmed, new entries are disabled.
- If an OCO leg fills, actual execution records update inventory, weighted-average cost basis, realized PnL and fee totals by currency. The OCO sibling must reach a terminal state before the next entry.
- Unmanaged Spot orders are checked account-wide across normal, TP/SL, OCO and conditional order filters. An unrelated manual order on any symbol enters a safety hold.
- Parent fills must be fully represented by persisted unique execution IDs before another entry is considered.
- Pending/active/closed protection state is durable. Both OCO legs are reconciled from realtime and history, including terminal children; partial exits must leave protective order quantity equal to remaining bot-owned inventory within the venue lot step.
- Start/Stop, cancel, manual reconciliation, credential rotation and final order submission are serialized. Generation checks prevent a stale market-data tick from submitting after Stop/restart.
- Stop disables new entries and cancels pending bot entry orders. It deliberately leaves active OCO protection in place for any open bot position; a stopped bot continues a read-only reconciliation alarm until the position and child orders are terminal.
- API key replacement/disconnect is blocked while the bot is running, a position exists, an order/fill is unresolved, or OCO protection is still active.

## UI/API

- `POST /api/bot/start` — start the Demo Spot cycle with symbol and per-order budget.
- `POST /api/bot/stop` — stop new entries and request cancellation of pending entry orders.
- `GET /api/bot/status` — current state, inventory and PnL.
- `GET /api/bot/journal` — orders, actual fills, fees and lifecycle events.
- `POST /api/bot/orders/:clientOrderId/cancel` — cancel a managed pending entry order.
- `POST /api/bot/reconcile` — refresh exchange order history, OCO children and fills after a safety hold.

## Open-source components and compatibility choices

- Cloudflare `python-workers-examples` and `workers-py` / `pywrangler` provide the Python Worker runtime/deployment pattern.
- The existing project continues to use CCXT for the normal Python exchange-adapter architecture. The Cloudflare Worker uses Bybit V5 REST directly with WebCrypto because the Python Worker is Pyodide and should not rely on native/threaded SDK transports.
- Bybit's official `pybit` SDK uses `requests` and `websocket-client`; it is not embedded in the Pyodide Worker.

## Validation required before calling this production-ready

CI verifies Python policy logic and the Worker bundle. A real Demo session must still verify that the account's Bybit Demo environment accepts the Spot attached OCO parameters, exposes child OCO orders through the order endpoints, and returns all fills/fee currencies as expected. Until that venue-level check is completed, do not treat the runtime as production-ready. Live execution is not implemented.