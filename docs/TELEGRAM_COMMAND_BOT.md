# Private Telegram command bot

The Telegram bot is a private command interface for the existing Bybit Demo
Spot controller. It does not use a Telegram Mini App or Web App.

## Owner-only security

Configure these as encrypted secrets on the **autonomous-trading-bot-private-pwa**
Cloudflare Worker (not on the separate Python engine Worker):

- `TELEGRAM_BOT_TOKEN`: token created with BotFather.
- `TELEGRAM_WEBHOOK_SECRET`: a random secret of 32+ characters used by Telegram's webhook header.
- `TELEGRAM_ALLOWED_USER_ID`: the owner's numeric Telegram user ID.

The webhook accepts only POST requests with Telegram's
`X-Telegram-Bot-Api-Secret-Token` header. It processes only a private chat
where both sender ID and chat ID exactly match `TELEGRAM_ALLOWED_USER_ID`.
Other users and group messages are silently ignored.

## Webhook registration

After deploying the Worker and setting all three secrets, register
`https://<worker-host>/telegram/webhook` with Telegram Bot API `setWebhook`,
using the same `TELEGRAM_WEBHOOK_SECRET` as `secret_token`.

## Commands

- `/start`, `/help` — command list
- `/status`, `/activity` — bot and exchange activity
- `/connect` — opens the existing authenticated HTTPS account page
- `/balance` — Bybit Demo equity and wallet balances
- `/positions` — bot-managed Spot inventory and Bybit linear positions
- `/orders` — current open orders
- `/pnl` — bot-ledger realized and unrealized P&L, with completeness flag
- `/startbot [SYMBOL] [USDT]` — starts the existing SMA(5/20) Demo Spot strategy
- `/pause`, `/stop`, `/kill` — disable new entries and run the controller stop flow
- `/reconcile` — reconcile orders and fills; does not restart the bot
- `/journal` — recent controller events
- `/settings` — current Demo strategy configuration
- `/disconnect` — remove saved Bybit Demo credentials when safe

## Scope and limitations

The command bot uses the existing Cloudflare Durable Object `BotController`.
It does not use the separate Python Runtime Worker. The only configured venue
is Bybit Demo Spot. The strategy is SMA(5/20), with the controller's existing
5–25 USDT per-entry limit. No Live API endpoint is exposed.

API keys must be entered only on the authenticated HTTPS account page. Never
send API keys or secrets in Telegram. P&L is the controller's bot-owned ledger,
not whole-account performance. Wallet balances and exchange positions are
reported separately.
