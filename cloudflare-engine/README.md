# Cloudflare Python Engine

This Worker is the Python strategy/risk compute plane for the private Bybit Demo PWA. It is called through a Cloudflare Service Binding using cross-language Worker RPC; it is not exposed as a public HTTP API.

## Runtime split

- Python Worker: deterministic SMA(5/20) evaluation and Decimal-only Spot risk checks. It has no exchange credentials and cannot submit or cancel orders.
- TypeScript Worker: authenticated user control plane and Bybit Demo REST gateway.
- Durable state: owned by the execution controller before unattended cycles are enabled; Python isolate memory is never treated as durable storage.

## First increment

The first runtime increment supports Bybit Demo Spot proposals only:
- BTC/USDT-style symbols, closed 1-minute candle inputs;
- long-only entry and inventory-reducing exit proposals;
- hard operator caps: 25 USDT/order, 100 USDT/position, 250 USDT gross exposure, 3% daily loss, 10% drawdown, 20% equity/order and 2% protective stop;
- stale market/account data and unknown/inactive markets fail closed;
- strategy output is a proposal only. The exchange execution gateway must independently validate it and persist idempotency state before any order.

Derivatives, multi-symbol scheduling, model training and live-account support are intentionally not enabled by this increment.

## Development

The pure engine_core.py module is dependency-free and tested under CPython. The Cloudflare runtime is Pyodide; threading, multiprocessing, native extensions and persistent local files are not used. Package installation and deployment use workers-py / pywrangler as documented by Cloudflare.