# Private Telegram command bot

The Telegram bot is the only trading control interface. There is no Telegram Mini App or web trading dashboard. The HTTPS page is retained solely for secure Bybit Demo API credential entry; keys must never be sent in Telegram messages.

## Owner-only security

Configure these encrypted secrets on the `autonomous-trading-bot-private-pwa` Cloudflare Worker:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_WEBHOOK_SECRET`
- `TELEGRAM_ALLOWED_USER_ID`

The webhook accepts only Telegram POST requests with the matching secret header and private messages from the configured owner. The `autonomous-trading-bot-private-pwa` Worker owns the webhook; its scheduled check verifies and restores that endpoint without dropping pending updates. Telegram update IDs are deduplicated in the main `autonomous-trading-bot-auth` D1 database.

## Command menu

The bot replaces Telegram's command menu on `/start` with the current set:

- `/start`, `/help` — command list
- `/status` — bot, exchange, strategy and safety state
- `/activity` — last engine cycle and recent activity
- `/engine` — Python engine health
- `/connect`, `/disconnect` — secure Demo account connection / removal
- `/balance` — Bybit Demo wallet and assets
- `/positions` — exchange positions and bot-owned Spot inventory
- `/orders` — open exchange orders
- `/trades` — recent recorded executions
- `/pnl` — bot-ledger realized and unrealized P&L, fee completeness
- `/report` — consolidated live snapshot of engine, strategy, account, P&L, positions, orders, fills and safety state
- `/risk` — reconciliation hold and current risk-control state
- `/settings` — active Demo strategy configuration
- `/startbot [SYMBOL] [USDT]` — start existing Demo Spot strategy
- `/pause`, `/stop`, `/kill` — stop new entries through the controller
- `/reconcile` — reconcile orders and fills
- `/journal` — recent controller events

## Execution scope

The command bot uses the Cloudflare Durable Object `BotController`. The available strategy is SMA(5/20) on Bybit Demo Spot. The existing per-entry budget guard remains 5–25 USDT. No live-order endpoint is exposed.

`/stop` and `/kill` stop new entries and run the controller's cancellation/reconciliation flow; they do not promise forced liquidation of an existing position. `/report` is a current-state report, not a fabricated historical account statement. P&L is the bot-owned ledger, not whole-account performance. Wallet balances and exchange positions are reported separately.

API keys are entered only through the authenticated HTTPS credential page and are encrypted before storage.
