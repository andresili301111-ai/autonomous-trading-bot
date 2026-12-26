import { createRemoteJWKSet, jwtVerify } from "jose";

interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  ACCESS_TEAM_DOMAIN?: string;
  ACCESS_AUD?: string;
  OWNER_EMAIL?: string;
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store, private", "x-content-type-options": "nosniff" },
});

function secure(response: Response): Response {
  const headers = new Headers(response.headers);
  headers.set("Content-Security-Policy", "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; upgrade-insecure-requests");
  headers.set("Referrer-Policy", "no-referrer");
  headers.set("X-Content-Type-Options", "nosniff");
  headers.set("X-Frame-Options", "DENY");
  headers.set("X-Robots-Tag", "noindex, nofollow, noarchive");
  headers.set("Cross-Origin-Resource-Policy", "same-origin");
  headers.set("Permissions-Policy", "camera=(), microphone=(), geolocation=()");
  headers.set("Cache-Control", "private, no-store, max-age=0");
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
}

async function verifyOwner(request: Request, env: Env): Promise<string | null> {
  const team = env.ACCESS_TEAM_DOMAIN?.trim();
  const audience = env.ACCESS_AUD?.trim();
  const owner = env.OWNER_EMAIL?.trim().toLowerCase();
  const assertion = request.headers.get("cf-access-jwt-assertion");
  if (!team || !audience || !owner || !assertion) return null;
  if (!/^[a-z0-9-]+\.cloudflareaccess\.com$/i.test(team)) return null;
  const issuer = "https://" + team;
  try {
    const jwks = createRemoteJWKSet(new URL(issuer + "/cdn-cgi/access/certs"));
    const { payload } = await jwtVerify(assertion, jwks, { issuer, audience, algorithms: ["RS256"] });
    const email = typeof payload.email === "string" ? payload.email.trim().toLowerCase() : "";
    return email && email === owner ? email : null;
  } catch { return null; }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    if (request.method !== "GET" && request.method !== "HEAD") return secure(json({ error: "method_not_allowed" }, 405));
    const email = await verifyOwner(request, env);
    if (!email) return secure(json({ error: "unauthorized" }, 401));
    if (url.pathname === "/api/session") return secure(json({ authenticated: true, email }));
    if (url.pathname === "/api/health") return secure(json({ status: "gateway_online", trading_engine: "not_connected", execution: "disabled" }));
    if (url.pathname.startsWith("/api/")) return secure(json({ error: "not_found" }, 404));
    return secure(await env.ASSETS.fetch(request));
  },
};