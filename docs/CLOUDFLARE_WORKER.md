# Cloudflare Telegram webhook gateway

## Responsibility boundary

This Worker is an HTTPS ingress and authenticated forwarding layer. It is not
the Python trading engine and does not calculate signals, approve risk, place
orders, or store exchange credentials. The Python service remains responsible
for deterministic processing and must independently enforce risk limits.

The gateway accepts Telegram webhook updates at `POST /telegram/webhook`,
checks Telegram's `X-Telegram-Bot-Api-Secret-Token` header, validates
`update_id`, and forwards the unchanged JSON body to the configured Python
backend over HTTPS. It sends a backend bearer token and a stable idempotency
key derived from the Telegram update ID.

The backend must deduplicate repeated `update_id` values. Telegram retries
webhook deliveries after retryable failures, so processing must be idempotent.
The backend endpoint contract is:

- Method: `POST`
- Content-Type: `application/json`
- Header: `Authorization: Bearer <BOT_BACKEND_TOKEN>`
- Header: `X-Telegram-Update-Id: <integer>`
- Header: `Idempotency-Key: telegram-update-<integer>`
- Body: original Telegram Update JSON

A 2xx backend response acknowledges the update to Telegram. A missing backend,
network error, or non-2xx backend response returns a retryable error. The Worker
does not log update bodies, authorization headers, or secrets.

## Cloudflare settings

- Root directory: `/`
- Build command: `npm run build`
- Deploy command: `npm run deploy`
- Production branch: `main` after this feature branch has been reviewed and merged.

Set these Worker secrets using Wrangler:

```bash
npx wrangler secret put TELEGRAM_WEBHOOK_SECRET
npx wrangler secret put BOT_BACKEND_TOKEN
```

Set the backend URL as a Worker secret too, so the deployment-specific
endpoint is not committed to source control:

```bash
npx wrangler secret put BOT_BACKEND_URL
```

The Worker requires an HTTPS URL. The URL is treated as secret configuration
for operational privacy, even though it is not an authentication credential.

Deploy:

```bash
npm install
npm run build
npm run deploy
```

Check:

```bash
curl https://<your-worker-domain>/health
```

The health response reports only whether required settings are present; it
never returns secret values.

## Register Telegram webhook

After deploying, set the webhook URL to
`https://<your-worker-domain>/telegram/webhook` and supply the same
`TELEGRAM_WEBHOOK_SECRET` value as Telegram's `secret_token` parameter when
calling Telegram's `setWebhook` method. Keep the token out of source control
and chat messages.

## Current limitation

The repository does not yet contain a running Python HTTP backend or a
Telegram bot handler. Until that service is implemented and deployed,
the Worker deliberately returns HTTP 503 for valid updates so Telegram retries
instead of silently discarding them. Do not register this endpoint for
production bot traffic until the backend is ready and tested.
