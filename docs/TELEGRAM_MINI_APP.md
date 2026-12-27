# Private Telegram Mini App Setup

The Mini App is served by the same Cloudflare Worker at:

https://autonomous-trading-bot.fernjs44.workers.dev/app

It is a hand-authored HTML/CSS/JavaScript market monitor with no frontend
framework or dashboard template. It displays the latest completed candle
fetched from a selected public exchange API and the service's connection
status. It does not show simulated balances or simulated fills, and it does
not send orders.

Every private API call includes Telegram's raw Telegram.WebApp.initData in the
Authorization header as tma <initData>. The Worker verifies the HMAC-SHA-256
signature with the bot token, rejects expired initData, and compares the
signed Telegram user ID with the secret TELEGRAM_ALLOWED_USER_ID. A browser
visit outside Telegram cannot read the private API. The webhook also requires
the configured numeric owner ID and a private Telegram chat; all other
accounts/chats are ignored.

## Cloudflare Worker secrets

Set these under Worker Settings as encrypted secrets:

- TELEGRAM_BOT_TOKEN
- TELEGRAM_WEBHOOK_SECRET
- TELEGRAM_ALLOWED_USER_ID — numeric Telegram user ID of the sole owner.

Do not commit these values or send bot tokens in chat. If a bot token is ever
exposed, revoke it with BotFather and replace the Worker secret.

## Webhook

Set the webhook URL to:

https://autonomous-trading-bot.fernjs44.workers.dev/telegram/webhook

Set Telegram's webhook secret_token to the exact value stored in
TELEGRAM_WEBHOOK_SECRET. Then send /start to the bot from the owner account.
The bot installs its command list, sends a Mini App launch button, and sets a
per-chat menu button.

## Commands

- /start — owner welcome and Mini App button
- /app — open the Mini App
- /status — service and account-connection status
- /markets — list public market-data exchanges
- /help — command list

The Mini App currently monitors public market data only. Authenticated
exchange accounts and live order execution are not yet implemented. Paper
Trading and simulated order controls have been removed rather than presented
as real trading features.
