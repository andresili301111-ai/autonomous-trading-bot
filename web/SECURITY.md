# Private PWA security checklist

## Password authentication

- [x] Password is read only from the encrypted Worker secret `APP_ACCESS_PASSWORD`; it is never shipped to browser code.
- [x] Login accepts same-origin JSON POST requests only and rejects oversized or malformed bodies.
- [x] Password comparison uses SHA-256 digests and a constant-time byte comparison.
- [x] Successful login creates a signed HMAC session cookie with HttpOnly, Secure, SameSite=Strict, Path=/ and a 30-day expiry.
- [x] Session verification is performed by the Worker on every API request.
- [x] Logout expires the session cookie.
- [x] Failed login attempts are rate-limited per pseudonymized client IP in D1.
- [ ] Configure the encrypted Worker secret `APP_ACCESS_PASSWORD` (minimum 16 characters).
- [ ] Verify login, invalid password, rate limiting, session persistence, logout, and unauthenticated API rejection in the deployed environment.
- [ ] Ensure the Worker is the only origin for the hostname; static assets must not be exposed through a second hostname.
- [ ] If Cloudflare Access is enabled at the edge, restrict it to the owner and require MFA. The Worker does not independently validate Access JWTs.

## Operational notes

The PWA currently contains only a protected presentation shell. It is not connected to the Python engine, exchange Demo accounts, database-backed trading state, or order execution. The `/api/health` endpoint reports gateway status only. Never interpret gateway availability as proof that the trading engine is online.

The authentication rate-limit database stores keyed hashes of client IP addresses rather than raw IP addresses. No exchange keys or trading actions exist in browser code.
