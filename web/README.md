# Autonomous Trading Bot — Private PWA and Bybit Demo

The private PWA is connected to a Cloudflare Worker, D1 credential store, Durable Object execution controller, and the separately deployed Python strategy engine. The current website connection form supports **Bybit Demo only**. The selector is intentionally disabled for other exchanges; Binance and OKX are not connected to this website flow.

## Local development

Run `npm install`, `npm run dev`, and `npm test`. The Worker safety-helper tests run on Node 22.

## Required Cloudflare configuration

Configure these resources before using the connection form:

1. D1 binding `AUTH_DB` and the SQL migrations in `web/migrations`.
2. Encrypted Worker secret `APP_ACCESS_PASSWORD` (at least 16 characters).
3. Encrypted Worker secret `DEMO_CREDENTIALS_ENCRYPTION_KEY`: exactly 32 random bytes, encoded as base64 or 64-character hexadecimal. Generate it once with `openssl rand -base64 32` or `openssl rand -hex 32`, then set it with `npx wrangler secret put DEMO_CREDENTIALS_ENCRYPTION_KEY`.
4. Keep the encryption key stable. Replacing it without re-encrypting the saved credentials makes previously stored API credentials undecryptable.
5. Optional `OWNER_EMAIL` is only a workspace label, not identity verification.

The GitHub Actions deployment workflow always sets `OWNER_EMAIL`. If repository Actions secrets named `APP_ACCESS_PASSWORD` and `DEMO_CREDENTIALS_ENCRYPTION_KEY` are present, it syncs them to the Worker; otherwise, the corresponding secrets must already exist in Cloudflare. The workflow emits warnings when either is not supplied. Keep both secrets stable: changing `APP_ACCESS_PASSWORD` changes the derived credential-owner key, and changing the encryption key prevents decryption of stored credentials. Rotate either only with a deliberate credential migration. Do not generate a new encryption key on every deployment.

## Bybit Demo API key setup

1. Sign in to Bybit on the main website and switch the account interface to **Demo Trading**.
2. While still in Demo Trading mode, open the user menu and create an API key there. Do not use a Live key or a Testnet key.
3. Use a system-generated HMAC key pair. The current Worker signs requests with HMAC-SHA256; RSA-generated keys are not supported by this connection form.
4. Grant account read access and the required Spot trading permission to the Demo key. Do not grant withdrawals or transfers.
5. Enter that Demo API key and its matching secret in the website. The Worker verifies the key information and Unified Trading Account wallet balance before storing the credentials encrypted with AES-GCM.

The Worker calls Bybit's Demo REST endpoint `https://api-demo.bybit.com`. It does not call Live trading endpoints, transfer endpoints, or withdrawal endpoints.

**IP and regional access:** If Bybit returns error `10010`, the API key is restricted to IP addresses that do not include the Cloudflare Worker egress address. Adding your laptop/home IP will not fix this server-side connection. This Worker deployment does not configure a dedicated static egress IP; do not whitelist broad shared Cloudflare IP ranges as a workaround. A dedicated egress setup would need to be provisioned and secured separately. Error `10024` is a Bybit compliance/regional-access block, not an incorrect API secret; ask Bybit whether Demo API access is supported for your account jurisdiction.

## Current website trading scope

- Bybit Demo Spot only; current strategy is SMA(5/20).
- Order notional is limited by the controller to 5–25 USDT per entry.
- Entry orders include attached Stop Loss and Take Profit; the controller verifies protective orders and pauses in a reconciliation hold if protection cannot be confirmed.
- The Python strategy service must also report healthy before Start is enabled.
- A successful key check confirms API authentication and account read access. It does not by itself prove that an order can be created, filled, and protected. Validate the full lifecycle on Demo before relying on the bot.

## Security

- API credentials are encrypted server-side and are never rendered back into the browser.
- Never paste API secrets into chat, issues, logs, or commits.
- Keep withdrawals and transfers disabled.
- Never interpret a successful CI build or Worker deployment as proof of a successful live Demo API connection.


### Demo Spot symbol preflight

Before enabling the strategy, the Worker compares the selected market's exchange base-coin wallet balance with the bot's own persisted inventory. Any difference blocks Start with a clear message. This is intentional: Bybit Demo accounts may be initialized with BTC and ETH balances, so the default `BTCUSDT` market can be blocked until that BTC is removed from the Demo wallet or a different symbol with no pre-existing base balance is selected. The bot does not adopt or sell manually held assets.


### Supported Bybit API environment

The current website integration is specifically for **Bybit Global Demo** and sends authenticated and public REST requests to `https://api-demo.bybit.com`. It does not currently support Bybit EU API credentials or the separate Bybit EU Demo environment. Bybit's API integration guidance identifies a separate `api.bybit.eu` mainnet host for EEA users, and the Bybit EU API documentation is separate from the Global V5 Demo guide. Do not assume a Global Demo API key will authenticate against a Bybit EU account. EU Demo API endpoint and account-balance endpoint compatibility must be implemented and verified separately before enabling it.
