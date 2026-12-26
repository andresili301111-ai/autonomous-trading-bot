# Autonomous Trading Bot — Private PWA

An isolated web application; it does not replace or modify the Python research core.

## Local development

Run npm install, then npm run dev. The production gateway intentionally denies all requests without a valid Cloudflare Access JWT. Do not add a production bypass or demo authentication.

## Cloudflare deployment prerequisites

1. Create a Cloudflare Access self-hosted application for the exact PWA hostname.
2. Add one Allow policy containing only the owner's verified email. Do not add Everyone, wildcard email domains, or public bypass policies.
3. Require MFA in the Access authentication policy.
4. Copy the Access application's AUD tag.
5. Set Worker variables ACCESS_TEAM_DOMAIN, ACCESS_AUD, and OWNER_EMAIL. The Worker independently validates JWT signature, issuer, audience, and exact owner email.
6. Add GitHub Actions repository secrets CLOUDFLARE_API_TOKEN and ATB_OWNER_EMAIL. The account ID, Access issuer and application AUD are already bound in the Worker config; the owner email is injected as a Worker secret during production deployment.
7. Merge the reviewed PR to main only when ready; the main-branch workflow builds and deploys the Worker. For local deployment, use npm run deploy after configuring the Worker secret separately.
7. Verify an unauthenticated request gets 401, the owner can sign in, and a different authenticated email gets 401.
8. Keep the Worker and Access app on the same hostname; do not expose an alternate static-assets hostname.

## Security model

- Cloudflare Access is the edge identity gate; the Worker repeats JWT validation as defense in depth.
- No public CORS policy; only GET and HEAD are accepted until authenticated backend routes are designed.
- No exchange credentials or trading controls are present in this frontend.
- HTML, scripts, styles and API responses are served only after successful owner JWT verification.
- Responses are private/no-store; the service worker is network-only and clears Cache Storage.
- The UI displays unavailable states instead of invented portfolio, market, risk or execution values.
- The PWA is a presentation shell, not connected to the Python engine and cannot place orders.

Do not commit real email addresses, Access AUD tags, API keys, or secrets. Configure them in Cloudflare. Production is not private until the Access allow policy and Worker variables are configured and tested.