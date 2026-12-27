# Bybit Demo read-only connection

The private PWA can verify and retain a Bybit Demo API keypair for read-only account
access. Credentials are encrypted with AES-256-GCM using a dedicated Cloudflare
Worker secret and stored as ciphertext in the existing D1 database.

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
Worker verifies the key against `https://api-demo.bybit.com/v5/account/wallet-balance`
before encrypting and storing it. Only read operations are implemented:
wallet balance, linear USDT positions, and open Spot/linear orders.

Use a Bybit Demo key with read-only permissions. Do not grant trade, transfer,
withdrawal, or asset-management permissions. The Worker has no order placement,
amendment, cancellation, transfer, or withdrawal route.

The PWA reports the exchange as connected only after a successful authenticated
Demo API response. The trading engine remains unavailable and Start remains
disabled until a separately hosted Python Engine is integrated. This connection
does not enable trading.

Disconnect deletes the stored encrypted keypair. Rotating or removing the
encryption secret makes previously stored credentials unreadable; disconnect
before rotating it.
