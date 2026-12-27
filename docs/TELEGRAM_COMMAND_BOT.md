# Private Telegram command bot

The Telegram bot is a private command interface for the existing Bybit Demo
Spot controller. It does not use a Telegram Mini App or Web App.

## Owner-only security

Configure these as encrypted Cloudflare Worker secrets (never commit them):

- `TELEGRAM_BOT_TOKEN`: token created with BotFather.
- `TELEGRAM_WEBHOOK_SECRET`: a random secret of 32+ characters used by Telegram's webhook header.
- `TELEGRAM_ALLOWED_USER_ID`: the owner's numeric Telegram user ID.

The webhook accepts only POST requests with Telegram's
`X-Telegram-Bot-Api-Secret-Token` header. It processes only a private chat
where both sender ID and chat ID exactly match `TELEGRAM_ALLOWED_USER_ID`.
Other users and group messages are silently ignored.

## Webhook registration

After deploying the Worker and setting all three secrets, register:

`https://<worker-host>/telegram/webhook`

Use Telegram Bot API `setWebhook` with the same `TELEGRAM_WEBHOOK_SECRET`
as the `secret_token`. Do not put the bot token in source control or chat.

## Commands

- `/start`, `/help` — command list
- `/status`, `/activity` — bot, exchange and engine activity
- `/connect` — opens the existing authenticated HTTPS account page
- `/balance` — Bybit Demo equity and wallet balances
- `/positions` — bot-managed Spot inventory and Bybit linear positions
- `/orders` — current open orders
- `/pnl` — bot-ledger realized and unrealized P&L, with completeness flag
- `/startbot [SYMBOL] [USDT]` — starts the existing SMA(5/20) Demo Spot strategy
- `/pause`, `/stop`, `/kill` — disable new entries and run the controller's stop flow
- `/reconcile` — reconcile orders and fills; does not restart the bot
- `/journal` — recent controller events
- `/settings` — current Demo strategy configuration
- `/disconnect` — remove saved Bybit Demo credentials when no managed
  position, active order, or protective order prevents it

## Scope and limitations

The current execution controller is the Cloudflare Durable Object
`BotController`, not the separate Python Runtime from PR #139. The Python
Runtime currently provides recovery, health and read-only reconciliation; it
does not yet run the strategy or place orders.

The only configured venue in this increment is Bybit Demo Spot. The strategy
is SMA(5/20), and the existing controller enforces a 5–25 USDT per-entry
budget. No Live API endpoint is exposed.

API keys must be entered only on the existing authenticated HTTPS account
page. Never send keys or secrets in Telegram messages. P&L is the controller's
bot-owned ledger, not whole-account performance. Exchange positions and
wallet balances are shown separately.
