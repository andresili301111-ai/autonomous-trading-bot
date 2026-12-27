# Upstream design review: trading system boundaries

Reviewed on 2026-12-26 before adding the Cloudflare webhook gateway.

## Projects reviewed

1. **NautilusTrader** — https://github.com/nautechsystems/nautilus_trader
   - Relevant mechanism: deterministic event-driven trading architecture and
     explicit separation of execution/risk responsibilities.
   - Applied here: Cloudflare is only an ingress adapter; strategy, risk, and
     execution responsibilities remain outside the Worker.

2. **VeighNa (vn.py)** — https://github.com/vnpy/vnpy
   - Relevant mechanism: event-driven engine composition and gateway adapters.
   - Applied here: Telegram is treated as a transport gateway with a narrow
     request contract, not as a place to implement trading rules.

3. **QuantConnect LEAN** — https://github.com/QuantConnect/Lean
   - Relevant mechanism: distinct research, backtest, and live lifecycle stages.
   - Applied here: this Worker does not turn the research/backtest repository
     into a live-trading deployment. A future paper/live service needs separate
     acceptance gates.

## Scope decision

The current Python repository has no broker adapter, no live order routing,
and no Telegram HTTP backend. Therefore this increment adds only a secure
webhook forwarding boundary. It intentionally does not implement strategy
logic, exchange connectivity, order placement, or automatic strategy changes.
