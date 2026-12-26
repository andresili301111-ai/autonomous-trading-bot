# Private PWA security checklist

## Required before public deployment

- [ ] Cloudflare Access application exists for the exact hostname.
- [ ] Access Allow policy contains one exact owner email only.
- [ ] MFA is required.
- [ ] No bypass, Everyone, wildcard-domain, or service-token policy grants browser access.
- [ ] Worker variables ACCESS_TEAM_DOMAIN, ACCESS_AUD, OWNER_EMAIL are configured.
- [ ] Worker is the only origin for the hostname; static assets are not exposed through a second hostname.
- [ ] Unauthenticated requests receive 401 at the Worker (and are redirected to Access login at the edge).
- [ ] Owner identity receives 200 from /api/session.
- [ ] A different authenticated identity receives 401 from the Worker.
- [ ] Cache headers are private/no-store and no authenticated response is cached by the service worker.
- [ ] No exchange keys or trading actions exist in browser code.

## Operational notes

The repository is currently public. This does not grant access to the deployed PWA, but it does expose source code. Consider making the repository private separately if source confidentiality is required. Do not store credentials, Access secrets, exchange keys, or personal account data in Git.

The PWA currently contains only a protected presentation shell. The Python research engine, database, broker APIs, order execution, push notifications, and risk controls are not integrated. Never interpret the UI's online indicator as proof that the trading engine is online.
