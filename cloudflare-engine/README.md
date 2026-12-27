# Cloudflare Python Engine

This private Worker is the Python strategy/risk compute plane for Bybit Demo. The TypeScript Worker invokes it through a Cloudflare Service Binding and cross-language Worker RPC. It has no public trading API and never receives exchange credentials.

## Runtime split

- Python Worker: deterministic SMA(5/20) evaluation and Decimal-only Spot risk checks.
- TypeScript Worker: authenticated controls, signed Bybit Demo REST calls, order lifecycle and reconciliation.
- Durable Object: per-owner SQLite state, alarms, order/fill journal, accounting and recovery state.
- D1: encrypted Bybit Demo keypair storage.

## Enabled Demo scope

- Bybit Demo Spot only; one USDT-quoted symbol per bot, closed 1-minute candles.
- SMA(5/20) bullish cross entries; exits are exchange-managed Spot TP/SL OCO brackets, not simulated fills.
- Entry is a limit IOC order with attached market TP/SL: 2% stop-loss and 4% take-profit.
- Hard operator caps: 25 USDT/order, 100 USDT/position, 250 USDT gross non-cash exposure, 3% daily loss, 10% drawdown and 20% of equity/order. UI budget is 5–25 USDT.
- Stale market/account data, unknown/inactive markets, ask-price deviation above 0.25%, unmanaged open orders anywhere in the Spot account, missing OCO protection and unresolved exchange state fail closed.
- The final order size is independently checked at the executable ask against the configured budget, 25 USDT hard cap, 20% of account equity and available quote balance.
- Start/Stop, cancel, manual reconciliation, credential rotation and final order submission are serialized. Generation checks prevent a stale market-data tick from submitting after Stop/restart.
- Stop disables new entries and cancels managed pending entry orders. Existing exchange-side OCO protection remains active for open positions, and stopped-state alarms continue read-only reconciliation.

## Recovery and accounting

- Persist the deterministic client order ID and intent before POST /v5/order/create.
- If the submit outcome is ambiguous, pause in reconciliation hold and never retry with a new ID.
- Reconcile parent orders, OCO child orders and executions; deduplicate fills by execId.
- Store actual fill quantities, prices, fee amounts/currencies, weighted-average cost basis, realized and unrealized PnL using exact fixed-point accounting; fill insertion and accounting updates are atomic.
- A position is not treated as protected until both exchange-side OCO legs are found in realtime/history, their IDs and venue lot step are persisted, and each live leg's remaining quantity matches the bot-owned inventory. Pending/active/closed bracket state survives restarts.

## Explicit limitations

This is a conservative first Demo runtime, not the finished autonomous ML system. It does not enable derivatives, multiple simultaneous symbols, model training/promotion, cross-exchange routing or Live trading. The SMA strategy is a baseline rule, not a trained ML model. A Demo session must verify Bybit's attached Spot OCO behavior, fee currency and fill-history timing before unattended operation is considered validated.

## Runtime compatibility

The Python Worker is deliberately pure Python and stateless. Cloudflare executes it using Pyodide; threading, multiprocessing, native extensions and local persistent files are not used. Exchange networking and persistence stay in the TypeScript Worker and Durable Object. The project reuses the Cloudflare python-workers-examples / workers-py deployment model; the existing CCXT integration remains in the normal Python runtime. The Bybit pybit SDK uses requests and websocket-client, so it is not embedded in this Pyodide Worker.