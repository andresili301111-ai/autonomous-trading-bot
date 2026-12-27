# Bybit Demo connection

The private PWA accepts a read-write API key created specifically in Bybit Demo Trading. It verifies account access and, when the Demo API exposes it, API-key metadata, then encrypts the keypair with AES-256-GCM in D1 using the existing Cloudflare secret `DEMO_CREDENTIALS_ENCRYPTION_KEY`.

**No new encryption secret is required for the already configured Cloudflare Worker.** Do not rotate or delete that secret: previously stored credentials would become unreadable.

All exchange requests are pinned to `https://api-demo.bybit.com`. A Live API key is not supported. The application does not implement transfer, withdrawal, conversion, or asset-management endpoints, even if the Demo key reports additional permissions.

## Demo trading

The current Cloudflare execution slice is documented in [CLOUDFLARE_DEMO_ENGINE.md](CLOUDFLARE_DEMO_ENGINE.md). It adds a private Python strategy/risk Worker, a Durable Object execution controller, Start/Stop, Bybit Demo Spot order submission, exchange-side TP/SL OCO protection, fill/fee reconciliation and a trade journal.

Current limits: Spot only, one USDT-quoted symbol, one-minute SMA(5/20) entry, 25 USDT maximum per order, 100 USDT per position, 250 USDT gross non-cash exposure, 3% daily loss, 10% drawdown, 2% stop-loss and 4% take-profit. Futures and trained ML are not enabled.

Start is a user action in the PWA. Stop prevents new entries and cancels pending entry orders, but deliberately leaves protective OCO orders active for an existing position. If the exchange state cannot be reconciled, the controller enters a safety hold and will not submit another order.

## Permissions and credentials

- Use a key created inside Bybit Demo Trading, not a Live key.
- Read access and Spot trade permission are required for the currently enabled strategy. Bybit Demo may not expose the API-key metadata endpoint; in that case the PWA labels permissions as unverified instead of rejecting an otherwise valid account. Bybit itself still enforces Spot trade permission when an order is submitted.
- Additional API permission groups are not used by this application; there are no transfer or withdrawal routes.
- Never paste the API key or secret into ChatGPT or a source file. Enter them only into the authenticated PWA connection form.
- Disconnect deletes the encrypted keypair from D1. Rotating the encryption secret makes previously stored credentials unreadable.

## Deployment

GitHub Actions deploys the Python Worker first and then the private PWA Worker after changes are merged to main. The deployment is not considered complete until both workflows pass and the Cloudflare deployment is verified.

Venue-level Demo validation is still required for attached Spot OCO behavior, child order history, partial fills and fee currencies before unattended trading is considered fully validated.

## Regional API availability

The configured adapter targets **Bybit Global Demo** at `https://api-demo.bybit.com`. It must not be treated as interchangeable with Bybit EU. A CloudFront country-block response is an upstream access restriction, not an API-key or signature failure. Do not bypass it with a proxy, VPN, or a foreign egress IP. Bybit EU publishes a separate API environment; the supported EU API functions and any Demo-specific endpoint/key compatibility must be confirmed against Bybit's current documentation or support before this application switches endpoints. Until that is confirmed, the Global Demo connection remains unavailable from a blocked egress location and order submission must stay disabled.
