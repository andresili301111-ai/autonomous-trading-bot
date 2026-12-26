# Private PWA security checklist

## Password authentication

- [x] Password is read only from the encrypted Worker secret \`APP_ACCESS_PASSWORD\`; it is never shipped to browser code.
- [x] Login accepts same-origin JSON POST requests only and rejects oversized or malformed bodies.
- [x] Password comparison uses SHA-256 digests and a constant-time byte comparison.
- [x] Successful login creates a signed HMAC session cookie with HttpOnly, Secure, SameSite=Strict, Path=/ and a 30-day expiry.
- [x] Session verification is performed by the Worker on every API request; the browser cannot forge a session.
- [x] Logout expires the session cookie.
- [x] Failed login attempts are rate-limited per pseudonymized client IP in a dedicated EU D1 database (four attempts per 15-minute window; the fifth is blocked for the remainder of the window).
- [ ] Add encrypted Worker secret \`APP_ACCESS_PASSWORD\` to the exact production Worker \`autonomous-trading-bot-private-pwa\`; require at least 16 characters.
- [ ] Deploy the Worker and verify successful login, invalid password, rate limiting, session persistence, logout, and unauthenticated API rejection.
- [ ] Only after those checks pass, decide whether to remove Cloudflare Access at the edge. Keep it enabled until the password flow is verified.
- [ ] Ensure the Worker is the only origin for the hostname; static assets must not be exposed through a second hostname.
- [ ] No exchange keys or trading actions exist in browser code.

## Operational notes

The PWA currently contains only a protected presentation shell. The Python research engine, database-backed trading state, broker APIs, order execution, push notifications, and risk controls are not integrated. Never interpret the UI's online indicator as proof that the trading engine is online.

The authentication rate-limit database stores only keyed hashes of client IP addresses, not raw IP addresses. It is separate from the Telegram application database.
