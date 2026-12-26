# Paper Trading and Telegram Setup

## Paper API

The Worker uses a dedicated D1 database bound as `DB`. Paper-session routes
are protected by the Worker secret `BOT_API_TOKEN`. Do not put this token in
GitHub source files or a public client.

Required paper-session configuration fields:

| Field | Meaning |
|---|---|
| `symbol` | Uppercase Binance Spot symbol, e.g. BTCUSDT |
| `interval` | Supported Binance candle interval |
| `strategy` | Must explicitly be `sma_cross` (only supported paper strategy today) |
| `fast_period`, `slow_period` | Moving-average periods; fast must be smaller |
| `quantity` | Fixed simulated order quantity |
| `initial_cash` | Starting simulated cash |
| `fee_rate`, `slippage_rate` | Explicit simulated costs |
| `max_order_notional` | Maximum simulated order value |
| `max_position_notional` | Maximum total simulated position value |
| `max_daily_loss_fraction` | Daily loss threshold that blocks new exposure |
| `max_drawdown_fraction` | Peak-to-trough threshold that blocks new exposure |
| `max_open_positions` | Maximum simultaneous positions |

The Worker seeds moving-average state from historical completed candles and sets
the last processed timestamp to the session start. It therefore does not replay
historical crossovers as paper fills. The Cron Trigger checks running sessions
every minute and processes only new completed candles. Duplicate candle
timestamps are ignored.

A buy/sell signal formed at a candle close is queued and evaluated for a
simulated fill at the next candle open. The risk manager runs before each
simulated fill. A rejected order is discarded and recorded as the session's
last event. Fills are stored in D1.

## Telegram

Configure these Cloudflare Worker secrets:

- `TELEGRAM_BOT_TOKEN` — token from BotFather.
- `TELEGRAM_WEBHOOK_SECRET` — random secret used to authenticate Telegram's webhook.
- `BOT_API_TOKEN` — separate random bearer token for paper-session API access.

Then set the Telegram webhook URL to:

`https://autonomous-trading-bot.fernjs44.workers.dev/telegram/webhook`

Use Telegram's `setWebhook` method with the same `secret_token` value as
`TELEGRAM_WEBHOOK_SECRET`. The webhook currently supports `/start`, `/help`,
and `/status`. It does not place, modify, or cancel trades.

Do not share bot tokens in public messages, GitHub commits, screenshots, or
source files. If a token has been exposed, revoke it with BotFather and replace
the Cloudflare secret.

## Explicit safety boundary

This service has no live order execution. Paper-session settings are required
and must be reviewed by the operator. Do not add exchange credentials or
real-order endpoints as part of this setup.
