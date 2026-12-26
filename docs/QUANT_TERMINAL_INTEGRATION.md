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

## No-cost local runtime

The Flask dashboard can be run locally without Cloudflare Containers, a VPS, a new account connection, or a paid plan.

- `quant-terminal-pro/run_local.sh` creates a project-local virtual environment, installs the dashboard requirements, and starts the app on `127.0.0.1:8050`.
- The Flask entry point now binds to loopback by default. A public network bind requires an explicit `QTP_HOST` override and is not part of this setup.
- Exchange adapters remain disabled in the safe working config; no exchange credentials are required.
- The API bridge stays unavailable until a token is configured, and no browser-facing secret is created.

This makes the dashboard runnable on the user's own computer. It does not make it remotely accessible or continuously hosted.

## Remote deployment status

No remote Python host is available in the connected infrastructure. Cloudflare Containers were checked and require Workers Paid, which the account does not currently have. No upgrade, paid resource, VPS, DNS record, public origin, or new connection was created.

Remote access through the existing PWA therefore remains unimplemented. It requires a private Python host and a session-authenticated Worker proxy; do not expose Flask directly to the public internet.

## Not connected / not claimed

- Flask runtime is not deployed.
- The PWA does not yet proxy dashboard routes.
- No dashboard telemetry is presented as live.
- No exchange credentials are configured.
- No live order execution is enabled.
