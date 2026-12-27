# Bybit Demo connection

The private PWA accepts a read-write API key created specifically in Bybit Demo Trading. It verifies API-key metadata and account access, then encrypts the keypair with AES-256-GCM in D1 using the existing Cloudflare secret `DEMO_CREDENTIALS_ENCRYPTION_KEY`.

**No new encryption secret is required for the already configured Cloudflare Worker.** Do not rotate or delete that secret: previously stored credentials would become unreadable.

All exchange requests are pinned to `https://api-demo.bybit.com`. A Live API key is not supported. The application does not implement transfer, withdrawal, conversion, or asset-management endpoints, even if the Demo key reports additional permissions.

## Demo trading

The current Cloudflare execution slice is documented in [CLOUDFLARE_DEMO_ENGINE.md](CLOUDFLARE_DEMO_ENGINE.md). It adds a private Python strategy/risk Worker, a Durable Object execution controller, Start/Stop, Bybit Demo Spot order submission, exchange-side TP/SL OCO protection, fill/fee reconciliation and a trade journal.

Current limits: Spot only, one USDT-quoted symbol, one-minute SMA(5/20) entry, 0.25% maximum ask deviation, 25 USDT maximum per order, 100 USDT per position, 250 USDT gross non-cash exposure, 3% daily loss, 10% drawdown, 2% stop-loss and 4% take-profit measured from the executable ask. Final notional is checked against the selected budget, 20% of equity and available USDT. Futures and trained ML are not enabled.

Start is a user action in the PWA. Stop prevents new entries and cancels pending entry orders, but deliberately leaves protective OCO orders active for an existing position. Unmanaged open Spot orders on any symbol trigger a safety hold. Parent fills, partial fills and OCO child legs are reconciled from exchange history; partial-exit remaining quantities must match the bot's remaining inventory within venue precision. If the exchange state cannot be reconciled, the controller enters a safety hold and will not submit another order. Credential replacement or disconnect is blocked while the bot is running, a position exists, an order/fill is unresolved, or protective OCO orders remain active.

## Permissions and credentials

- Use a key created inside Bybit Demo Trading, not a Live key.
- Read access and Spot trade permission are required for the currently enabled strategy.
- Additional API permission groups are not used by this application; there are no transfer or withdrawal routes.
- Never paste the API key or secret into ChatGPT or a source file. Enter them only into the authenticated PWA connection form.
- Disconnect deletes the encrypted keypair from D1. Rotating the encryption secret makes previously stored credentials unreadable.

## Deployment

GitHub Actions deploys the Python Worker first and then the private PWA Worker after changes are merged to main. The deployment is not considered complete until both workflows pass and the Cloudflare deployment is verified.

Venue-level Demo validation is still required for attached Spot OCO behavior, child order history, partial fills and fee currencies before unattended trading is considered fully validated.