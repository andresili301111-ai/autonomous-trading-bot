# Private Telegram Mini App Setup

The Mini App is served by the same Cloudflare Worker at:

https://autonomous-trading-bot.fernjs44.workers.dev/app

It is a hand-authored HTML/CSS/JavaScript page with no frontend framework or
dashboard template. The page itself contains no private data. Every API call
must include Telegram's raw Telegram.WebApp.initData in the Authorization
header as tma <initData>.

The Worker verifies the HMAC-SHA-256 signature with the bot token, rejects
expired initData, and compares the signed Telegram user ID with the secret
TELEGRAM_ALLOWED_USER_ID. A browser visit outside Telegram therefore cannot
read the private API. The webhook also requires the configured numeric owner
ID and a private Telegram chat; messages from all other accounts/chats are
ignored.

## Cloudflare Worker secrets

Set these under the Worker settings as encrypted secrets:

- TELEGRAM_BOT_TOKEN
- TELEGRAM_WEBHOOK_SECRET
- TELEGRAM_ALLOWED_USER_ID — numeric Telegram user ID of the sole owner.
- BOT_API_TOKEN — independent random token for paper API routes.

Do not commit these values or send bot tokens in chat. If a bot token is ever
exposed, revoke it with BotFather and replace the Worker secret.

## Webhook

Set the webhook URL to:

https://autonomous-trading-bot.fernjs44.workers.dev/telegram/webhook

Set Telegram's webhook secret_token to the exact value stored in
TELEGRAM_WEBHOOK_SECRET. Then send /start to the bot from the owner
account. The bot installs its command list, sends a Mini App launch button, and
sets a per-chat menu button.

## Commands

- /start, /app, /help, /status, /markets
- /pause, /resume, /stop for existing Paper Trading sessions only.

The Mini App offers the same pause/resume/stop controls. These controls affect
only the separate paper-session subsystem. They do not place exchange orders.

## Verification

Telegram documents that initDataUnsafe must not be trusted and that the raw
initData signature must be validated on the backend. This project follows
that model and also enforces an owner allowlist and a one-hour freshness limit.
