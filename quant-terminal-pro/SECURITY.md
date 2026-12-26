# Security

Quantum Terminal Pro Dashboard can queue trading actions. Treat it as sensitive
infrastructure.

## Required Practices

- Do not expose the dashboard to the public internet without authentication.
- Prefer SSH tunnel, VPN, or nginx with HTTPS and basic auth.
- Keep exchange API keys inside the bot, not inside the dashboard when possible.
- Test all manual actions in paper mode before live mode.
- Restrict EC2 security group access to your own IP.
- Keep `manual_actions.jsonl` writable only by the dashboard user and readable by
  the bot user.

## Live Trading Warning

The dashboard writes commands. Your bot adapter executes them. The adapter must
validate symbols, position state, paper/live mode, and exchange rules before
sending any order.


## API Bridge authentication

- The REST bridge fails closed when its configured token is absent (HTTP 503).
- Every `/api/v1/*` endpoint requires a matching bearer token; comparison is constant-time.
- Write requests require JSON and are subject to a configurable request-size limit.
- Set `QTP_API_TOKEN` (or the configured `api.token_env`) as a runtime secret. Never commit it.
- The bridge is not safe to expose publicly until this secret is configured and the service is placed behind the authenticated application gateway.
