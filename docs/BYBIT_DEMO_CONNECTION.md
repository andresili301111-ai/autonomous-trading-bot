# Bybit Demo account connection and permission verification

The private PWA verifies and retains a Bybit Demo API keypair encrypted with AES-256-GCM
using a dedicated Cloudflare Worker secret. The key is stored only as ciphertext in D1.
At connection time and during account refresh, the Worker calls Bybit's API-key-info
endpoint and reports whether Spot and/or linear derivatives order permissions are present.

## Cloudflare configuration

Generate a fresh 32-byte random key (for example, `openssl rand -base64 32`)
and add its output in Cloudflare Dashboard → Workers & Pages →
`autonomous-trading-bot-private-pwa` → Settings → Variables and Secrets as an
encrypted secret named `DEMO_CREDENTIALS_ENCRYPTION_KEY`. Do not reuse the PWA
login password or the Bybit API secret as the encryption key.

Apply the D1 migration before deploying the Worker:

```sh
npx wrangler d1 migrations apply autonomous-trading-bot-auth --remote
```

The PWA asks for the Bybit Demo API key and secret over same-origin HTTPS. The
Worker verifies the key using `GET /v5/user/query-api` and `GET
/v5/account/wallet-balance` on `https://api-demo.bybit.com` before encrypting and
storing it. A read-only key or a key with no Spot/Contract order permission is
rejected. Additional Wallet permissions do not prevent connection because this Worker is
scoped to the Bybit Demo API host and does not expose transfer or withdrawal
operations. Account refresh reads wallet balance, linear USDT
positions, and open Spot/linear orders.

Use only a key created inside Bybit Demo Trading, never a Live API key. The key
may report additional permissions, but this application does not implement or
call transfer, withdrawal, conversion, or asset-management endpoints. All
exchange requests use `https://api-demo.bybit.com`. The Worker still has no order
placement, amendment, or cancellation route; checking trade permission does not
execute trades.

The PWA reports the exchange as connected only after authenticated Demo account
and permission checks succeed. The Python Engine is not hosted or connected to the
PWA yet; Start remains disabled and no orders are placed by this connection. A
separate execution service and full startup reconciliation are required before a
controlled Demo order test can be enabled.

Disconnect deletes the stored encrypted keypair. Rotating or removing the
encryption secret makes previously stored credentials unreadable; disconnect
before rotating it.
