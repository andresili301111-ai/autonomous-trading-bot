# Quantum Terminal Pro integration into autonomous-trading-bot

## Current architecture

- The existing private application is a Cloudflare Worker serving the authenticated PWA from `web/dist`.
- Its authentication boundary is a signed HttpOnly session cookie verified in `web/worker/index.ts`.
- Quantum Terminal Pro is a separate Flask application. It uses server-side Python dependencies (Flask, pandas, NumPy, CCXT, and Alpaca SDK), Jinja templates, static assets, and local JSON/JSONL state files.
- A Cloudflare Worker cannot run this Flask process or its Python dependency stack as a normal Worker request handler.

## Required integration shape

1. Keep the upstream dashboard templates, CSS, JavaScript, and images unchanged.
2. Run Flask as a separate private Python service. Do not expose port 8050 directly to the public internet.
3. Put the service behind a private origin boundary (Cloudflare Containers/private networking or a private VPS/origin reached through Cloudflare Tunnel).
4. Add a same-origin Worker proxy under `/terminal/*`. The Worker must verify the existing PWA session before proxying and inject the Flask/API bridge token from a Worker secret. Never send that token to browser code.
5. Proxy the dashboard's page, static asset, and API routes consistently. Preserve upstream route paths and avoid rewriting the upstream CSS/JS.
6. Persist the service's state directory outside the container's ephemeral filesystem, with backups and explicit retention.
7. Keep exchange providers disabled and manual actions disabled until a separate paper-mode integration test and independent risk review pass.

## Security work completed in this branch

- The imported `/api/v1/*` bridge now fails closed with HTTP 503 when its token is missing.
- All bridge endpoints require a valid bearer token; comparison uses constant-time `hmac.compare_digest`.
- JSON write requests have a configurable content-length cap and must declare `application/json`.
- Regression tests cover missing credentials, invalid credentials, valid authenticated writes, and oversized payloads.

## Deployment blocker

The Cloudflare account connection was queried for the Containers application API. Cloudflare rejected the request because the account is not on the Workers Paid plan, which is required to deploy Containers. No plan upgrade, paid resource, VPS, DNS record, or public origin was created.

The integration cannot be safely made live until one private Python hosting target is available. The next viable choices are to enable Workers Paid for Cloudflare Containers or provide an already-existing private VPS/origin. Do not deploy the Flask service as a public unauthenticated endpoint.

## Not connected / not claimed

- Flask runtime is not deployed.
- The PWA does not yet proxy dashboard routes.
- No dashboard telemetry is presented as live.
- No exchange credentials are configured.
- No live order execution is enabled.
