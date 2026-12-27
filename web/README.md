# Autonomous Trading Bot — Private PWA

The PWA is a protected presentation shell. It is not connected to the Python trading engine and cannot submit exchange orders.

## Local development

Run `npm install`, then `npm run dev`.

## Production authentication

The Worker implements password-based authentication. Configure these Cloudflare resources before exposing the hostname:

1. Create the D1 database binding named `AUTH_DB` and apply the SQL schema declared in the Worker configuration.
2. Set the encrypted Worker secret `APP_ACCESS_PASSWORD` to a password of at least 16 characters.
3. Set `OWNER_EMAIL` to the intended account label. It is displayed in the workspace; it is not an identity verification mechanism.
4. Configure the hostname so this Worker is the only origin. Do not expose a second static-assets hostname.
5. If Cloudflare Access is enabled at the edge, keep its allow policy restricted to the owner and require MFA. Edge Access is an additional layer; it is not validated by this Worker.

The GitHub Actions workflow deploys on pushes to `main` when the required Cloudflare secrets are present. Verify the deployed Worker with unauthenticated, invalid-password, valid-password, rate-limit, session-expiry, and logout checks.

## Security model and current limitations

- Login accepts same-origin JSON POST requests only and limits request size.
- Sessions use signed HMAC cookies with HttpOnly, Secure and SameSite=Strict attributes.
- The Worker checks the session on every API request and rate-limits failed login attempts in D1.
- The UI displays unavailable states rather than fabricated market, account, risk, or execution values.
- No exchange credentials or order-execution controls are present in browser code.
- The health endpoint currently reports the gateway only. It must not be interpreted as proof that a Python engine, Demo exchange, or execution service is online.
- Trading controls are disabled until a separately authenticated engine API is implemented and integrated.

Never commit passwords, API keys, session secrets, or private credentials.
