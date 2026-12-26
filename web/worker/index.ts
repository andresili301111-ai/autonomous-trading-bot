interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  AUTH_DB: { prepare(sql: string): { bind(...values: unknown[]): { first<T>(): Promise<T | null>; run(): Promise<unknown> } } };
  APP_ACCESS_PASSWORD?: string;
  OWNER_EMAIL?: string;
}
const COOKIE = "atb_session";
const MAX_AGE = 30 * 86400;
const enc = new TextEncoder();
const json = (data: unknown, status = 200, headers?: HeadersInit) => {
  const h = new Headers(headers);
  h.set("content-type", "application/json; charset=utf-8");
  h.set("cache-control", "no-store, private, max-age=0");
  h.set("x-content-type-options", "nosniff");
  return new Response(JSON.stringify(data), { status, headers: h });
};
function secure(r: Response): Response {
  const h = new Headers(r.headers);
  h.set("Content-Security-Policy", "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; upgrade-insecure-requests");
  h.set("Referrer-Policy", "no-referrer"); h.set("X-Content-Type-Options", "nosniff"); h.set("X-Frame-Options", "DENY");
  h.set("X-Robots-Tag", "noindex, nofollow, noarchive"); h.set("Cross-Origin-Resource-Policy", "same-origin");
  h.set("Permissions-Policy", "camera=(), microphone=(), geolocation=()"); h.set("Cache-Control", "private, no-store, max-age=0");
  return new Response(r.body, { status: r.status, statusText: r.statusText, headers: h });
}
function b64(bytes: Uint8Array): string {
  let s = ""; for (const n of bytes) s += String.fromCharCode(n);
  return btoa(s).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
}
function unb64(s: string): Uint8Array {
  const v = s.replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(v + "=".repeat((4 - v.length % 4) % 4)), c => c.charCodeAt(0));
}
async function mac(secret: string, value: string): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(value)));
}
async function digest(value: string): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(value)));
}
function equal(a: Uint8Array, b: Uint8Array): boolean {
  if (a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i]; return d === 0;
}
function cookie(request: Request): string | null {
  for (const part of (request.headers.get("Cookie") ?? "").split(";")) {
    const i = part.indexOf("="); if (i >= 0 && part.slice(0, i).trim() === COOKIE) return part.slice(i + 1).trim();
  }
  return null;
}
function setCookie(value: string, age: number): string {
  return COOKIE + "=" + value + "; Path=/; Max-Age=" + age + "; HttpOnly; Secure; SameSite=Strict";
}
async function makeSession(secret: string): Promise<string> {
  const nonce = new Uint8Array(16); crypto.getRandomValues(nonce);
  const payload = b64(enc.encode(JSON.stringify({ v: 1, exp: Math.floor(Date.now()/1000) + MAX_AGE, nonce: b64(nonce) })));
  return payload + "." + b64(await mac(secret, "session:" + payload));
}
async function validSession(req: Request, secret: string): Promise<boolean> {
  const token = cookie(req); if (!token || token.length > 2048) return false;
  const [p, s, extra] = token.split("."); if (!p || !s || extra !== undefined) return false;
  try {
    if (!equal(await mac(secret, "session:" + p), unb64(s))) return false;
    const data = JSON.parse(new TextDecoder().decode(unb64(p))) as { v?: number; exp?: number };
    return data.v === 1 && typeof data.exp === "number" && data.exp > Math.floor(Date.now()/1000);
  } catch { return false; }
}
async function rateLimit(env: Env, req: Request, secret: string): Promise<number> {
  const now = Math.floor(Date.now()/1000);
  const ipKey = b64(await mac(secret, "rate:" + (req.headers.get("cf-connecting-ip") ?? "unknown")));
  await env.AUTH_DB.prepare("DELETE FROM auth_login_attempts WHERE updated_at < ?1").bind(now - 86400).run();
  const old = await env.AUTH_DB.prepare("SELECT blocked_until FROM auth_login_attempts WHERE ip_hash=?1").bind(ipKey).first<{blocked_until:number}>();
  if (old && old.blocked_until > now) return old.blocked_until - now;
  const row = await env.AUTH_DB.prepare("INSERT INTO auth_login_attempts(ip_hash,window_started_at,attempts,blocked_until,updated_at) VALUES(?1,?2,1,0,?2) ON CONFLICT(ip_hash) DO UPDATE SET window_started_at=CASE WHEN auth_login_attempts.window_started_at <= ?2-900 THEN ?2 ELSE auth_login_attempts.window_started_at END, attempts=CASE WHEN auth_login_attempts.window_started_at <= ?2-900 THEN 1 ELSE auth_login_attempts.attempts+1 END, blocked_until=CASE WHEN auth_login_attempts.window_started_at <= ?2-900 THEN 0 WHEN auth_login_attempts.attempts+1 >= 5 THEN ?2+900 ELSE auth_login_attempts.blocked_until END, updated_at=?2 RETURNING attempts,blocked_until").bind(ipKey, now).first<{attempts:number;blocked_until:number}>();
  if (!row) throw new Error("Rate limiter unavailable");
  return row.attempts >= 5 || row.blocked_until > now ? Math.max(1, row.blocked_until-now) : 0;
}
async function readLimited(req: Request, maxBytes: number): Promise<string | null> {
  if (!req.body) return "";
  const reader = req.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const part = await reader.read();
      if (part.done) break;
      size += part.value.byteLength;
      if (size > maxBytes) { await reader.cancel(); return null; }
      chunks.push(part.value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return new TextDecoder().decode(bytes);
}
async function handleLogin(req: Request, url: URL, env: Env): Promise<Response> {
  if (req.headers.get("Origin") !== url.origin) return json({error:"origin_not_allowed"},403);
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return json({error:"content_type_not_supported"},415);
  if (Number(req.headers.get("content-length") ?? "0") > 2048) return json({error:"request_too_large"},413);
  const secret = env.APP_ACCESS_PASSWORD;
  if (!secret || secret.length < 16 || !env.AUTH_DB) return json({error:"authentication_not_configured"},503);
  let body: unknown;
  try {
    const raw = await readLimited(req, 2048);
    if (raw === null) return json({error:"request_too_large"},413);
    body = JSON.parse(raw);
  } catch { return json({error:"invalid_request"},400); }
  const password = body && typeof body === "object" ? (body as {password?:unknown}).password : undefined;
  if (typeof password !== "string" || !password.length || password.length > 512) return json({error:"invalid_credentials"},401);
  try {
    const retry = await rateLimit(env, req, secret);
    if (retry) return json({error:"too_many_attempts",retry_after:retry},429,{"Retry-After":String(retry)});
    const [a,b] = await Promise.all([digest(secret),digest(password)]);
    if (!equal(a,b)) return json({error:"invalid_credentials"},401);
    const ipKey = b64(await mac(secret, "rate:" + (req.headers.get("cf-connecting-ip") ?? "unknown")));
    await env.AUTH_DB.prepare("DELETE FROM auth_login_attempts WHERE ip_hash=?1").bind(ipKey).run();
    return json({authenticated:true},200,{"Set-Cookie":setCookie(await makeSession(secret),MAX_AGE)});
  } catch { return json({error:"authentication_unavailable"},503); }
}
export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url), path = url.pathname;
    if (path === "/api/auth/login") {
      if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
      return secure(await handleLogin(req,url,env));
    }
    if (path === "/api/auth/logout") {
      if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
      if (req.headers.get("Origin") !== url.origin) return secure(json({error:"origin_not_allowed"},403));
      return secure(json({authenticated:false},200,{"Set-Cookie":setCookie("",0)}));
    }
    if (path.startsWith("/api/")) {
      if (req.method !== "GET" && req.method !== "HEAD") return secure(json({error:"method_not_allowed"},405));
      const secret = env.APP_ACCESS_PASSWORD;
      if (!secret || secret.length < 16 || !env.AUTH_DB) return secure(json({error:"authentication_not_configured"},503));
      if (!(await validSession(req,secret))) return secure(json({error:"unauthorized"},401));
      if (path === "/api/session") return secure(json({authenticated:true,email:env.OWNER_EMAIL?.trim() || "Workspace owner"}));
      if (path === "/api/health") return secure(json({status:"gateway_online",trading_engine:"not_connected",execution:"disabled"}));
      return secure(json({error:"not_found"},404));
    }
    if (req.method !== "GET" && req.method !== "HEAD") return secure(json({error:"method_not_allowed"},405));
    return secure(await env.ASSETS.fetch(req));
  }
};