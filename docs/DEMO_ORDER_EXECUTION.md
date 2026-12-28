# Demo order execution and lifecycle

## Scope

The read-only exchange adapters remain separate from the order-capable layer. CCXTDemoExecutionAdapter wraps an authenticated adapter whose account mode is Demo and whose CCXT environment switch has already been enabled. It refuses adapters without explicit Demo credentials.

Implemented in this increment:

- Market and order values are rounded through CCXT amount_to_precision and price_to_precision, then checked again against active status and amount/price/cost limits before submission.
- Market and limit order submission use short-lived risk-issued authorizations and deterministic client order IDs derived from the proposal UUID.
- New long exposure requires a risk-issued stop-loss price and positive CCXT `createOrder.stopLoss` feature metadata for that market. The adapter rounds the trigger price, validates it remains below the entry reference, and submits it as an attached market stop-loss in the same order request. If the exchange does not explicitly confirm support, entry submission is rejected before any order is sent.
- Derivative submission requires explicit leverage, margin mode and position mode. It calls CCXT set_position_mode, set_margin_mode and set_leverage before creating the order.
- Derivative sells must be reduce-only; inverse/unclassified contracts are rejected by this adapter until inverse settlement accounting is implemented.
- Cancel and fetch-order operations preserve partial-fill quantities and remaining quantity.
- Definitive pre-submit failures and venue rejections are distinguished from network/unknown outcomes. Only a definitive rejection releases the proposal's idempotency reservation; ambiguous outcomes keep the trading hold active.
- DemoOrderLifecycle persists accepted orders and deduplicated trade fills in SQLAlchemy. Repeated fill reports are idempotent.

## Reconciliation safety

TradingPipeline requires startup reconciliation by default and will not call the strategy before a complete report has been accepted. The adapter can fetch current open orders, bounded recent fills and current positions. This is not proof of complete order/fill history. Its reconciliation report deliberately sets complete=false and history_complete=false. TradingPipeline therefore keeps its execution hold active and will not resume from this report alone. DemoOrderLifecycle persists accepted orders, partial fills and explicit position reports; unmatched venue fills are recorded as external-fill-only orders, without inventing their original total order size. SQLite uses exact decimal text columns for every persisted financial value (order quantities/prices, fill quantities/prices/fees, and position quantities/prices/leverage) because SQLite NUMERIC can round-trip through binary floats; decimal-native databases continue to use NUMERIC columns. `Base.metadata.create_all()` only creates missing tables and does not change existing SQLite column types. Do not point the updated model at an existing SQLite trading database and assume it has been migrated. Back it up first; if it contains financial rows, reconcile/export them from the venue and move to a newly created database or perform a separately reviewed table-rebuild migration. SQLite values already coerced to REAL may have irrecoverably lost decimal precision, so a migration must not claim to restore precision that is no longer present. A later venue-specific reconciliation implementation must establish full coverage, persist all relevant order/fill/position reports, and only then return complete=true.

## Venue configuration

- Binance Demo: BINANCE_DEMO_API_KEY and BINANCE_DEMO_API_SECRET.
- Bybit Demo: BYBIT_DEMO_API_KEY and BYBIT_DEMO_API_SECRET.
- OKX Demo: OKX_DEMO_API_KEY, OKX_DEMO_API_SECRET and OKX_DEMO_API_PASSPHRASE.

Do not put credentials in the repository or logs. Use GitHub Actions secrets or a local secret manager. The public smoke run from the GitHub-hosted runner reported region blocks for Binance and Bybit; that is an unverified environment result, not a reason to bypass exchange restrictions.

## Upstream design references

- CCXT provides the maintained unified API for create/cancel order, clientOrderId, reduceOnly, timeInForce, leverage and margin-mode methods: https://github.com/ccxt/ccxt and https://docs.ccxt.com/docs/manual.
- Hummingbot's connector lifecycle is a reference for tracking accepted orders through fills and terminal states: https://hummingbot.org/connectors/connectors/architecture/order_lifecycle/.
- NautilusTrader's execution reconciliation is a reference for treating incomplete reports as unresolved and blocking strategy startup: https://nautilustrader.io/docs/latest/concepts/execution/reconciliation/.

## Stop-loss verification requirement

The adapter attaches a market stop-loss only when CCXT reports support for the exact market. For Bybit Spot, the required capability is `createOrder.attachedStopLossTakeProfit`, which represents the paired order-attached OCO TP/SL feature; the derivatives-style `createOrder.stopLoss` and `createOrder.takeProfit` flags are not the correct Spot capability checks. CI verifies the capability selection, parameter construction and fail-closed behavior with exchange fakes; it does not prove that a live exchange account accepted or activated the conditional order. Before enabling any autonomous Demo cycle, perform a small, manually authorized Demo-only validation and confirm the attached stop-loss is visible in the exchange's order/position details. Until complete historical reconciliation and this venue-specific protection check are implemented, the pipeline remains held and must not be described as ready for unattended trading.

## Upstream design references

These are architectural references; no upstream implementation is copied wholesale.
