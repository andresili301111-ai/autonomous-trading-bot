interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  AUTH_DB: { prepare(sql: string): { bind(...values: unknown[]): { first<T>(): Promise<T | null>; run(): Promise<unknown> } } };
  APP_ACCESS_PASSWORD?: string;
  OWNER_EMAIL?: string;
  DEMO_CREDENTIALS_ENCRYPTION_KEY?: string;
  PYTHON_ENGINE: { health(): Promise<{ready?: boolean; engine?: string; strategy?: string}>; evaluate(payload: Record<string, unknown>): Promise<Record<string, unknown>> };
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

type DemoCredentials = { apiKey: string; apiSecret: string };
type BybitEnvelope = { retCode?: number; retMsg?: string; result?: any };
function hex(bytes: Uint8Array): string {
  return Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
}
async function ownerKey(env: Env): Promise<string> {
  const secret = env.APP_ACCESS_PASSWORD;
  if (!secret) throw new Error("Authentication is not configured");
  return b64(await mac(secret, "demo-owner:" + (env.OWNER_EMAIL?.trim().toLowerCase() || "single-user")));
}
async function encryptionKey(env: Env): Promise<CryptoKey> {
  const encoded = env.DEMO_CREDENTIALS_ENCRYPTION_KEY;
  if (!encoded) throw new Error("demo_credentials_encryption_not_configured");
  const raw = unb64(encoded);
  if (raw.length !== 32) throw new Error("demo_credentials_encryption_key_invalid");
  return crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
}
async function encryptCredentials(env: Env, credentials: DemoCredentials): Promise<{iv:string;ciphertext:string}> {
  const iv = new Uint8Array(12); crypto.getRandomValues(iv);
  const key = await encryptionKey(env);
  const ciphertext = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, enc.encode(JSON.stringify(credentials)));
  return { iv: b64(iv), ciphertext: b64(new Uint8Array(ciphertext)) };
}
async function decryptCredentials(env: Env, iv: string, ciphertext: string): Promise<DemoCredentials> {
  const key = await encryptionKey(env);
  const clear = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(iv) }, key, unb64(ciphertext));
  const value = JSON.parse(new TextDecoder().decode(clear)) as DemoCredentials;
  if (typeof value.apiKey !== "string" || typeof value.apiSecret !== "string") throw new Error("stored_demo_credentials_invalid");
  return value;
}
async function bybitGet(credentials: DemoCredentials, path: string, params: Record<string,string>): Promise<BybitEnvelope> {
  const timestamp = String(Date.now());
  const recvWindow = "5000";
  const query = new URLSearchParams(Object.entries(params).sort(([a],[b]) => a.localeCompare(b))).toString();
  const signature = hex(await mac(credentials.apiSecret, timestamp + credentials.apiKey + recvWindow + query));
  const response = await fetch("https://api-demo.bybit.com" + path + (query ? "?" + query : ""), {
    method: "GET",
    headers: {
      "X-BAPI-API-KEY": credentials.apiKey,
      "X-BAPI-TIMESTAMP": timestamp,
      "X-BAPI-RECV-WINDOW": recvWindow,
      "X-BAPI-SIGN": signature,
      "Accept": "application/json"
    },
    signal: AbortSignal.timeout(10000)
  });
  if (!response.ok) throw new Error("bybit_http_" + response.status);
  const data = await response.json() as BybitEnvelope;
  if (data.retCode !== 0) throw new Error("bybit_api_" + String(data.retCode ?? "unknown"));
  return data;
}
type BybitPermissions = { spotTrade: boolean; contractTrade: boolean };
async function readBybitPermissions(credentials: DemoCredentials): Promise<BybitPermissions> {
  const response = await bybitGet(credentials, "/v5/user/query-api", {});
  const info = response.result ?? {};
  if (Number(info.readOnly) !== 0) throw new Error("bybit_api_key_read_only");
  const permissions = info.permissions ?? {};
  const spotTrade = Array.isArray(permissions.Spot) && permissions.Spot.includes("SpotTrade");
  const contractTrade = Array.isArray(permissions.ContractTrade) && permissions.ContractTrade.includes("Order");
  if (!spotTrade && !contractTrade) throw new Error("bybit_api_trade_permission_missing");
  return { spotTrade, contractTrade };
}

async function loadStoredDemo(env: Env): Promise<DemoCredentials | null> {
  const key = await ownerKey(env);
  const row = await env.AUTH_DB.prepare("SELECT iv,ciphertext FROM demo_exchange_credentials WHERE owner_key=?1")
    .bind(key).first<{iv:string;ciphertext:string}>();
  if (!row) return null;
  return decryptCredentials(env, row.iv, row.ciphertext);
}
async function handleDemoConnect(req: Request, url: URL, env: Env): Promise<Response> {
  if (req.headers.get("Origin") !== url.origin) return json({error:"origin_not_allowed"},403);
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return json({error:"content_type_not_supported"},415);
  if (Number(req.headers.get("content-length") ?? "0") > 4096) return json({error:"request_too_large"},413);
  if (!env.DEMO_CREDENTIALS_ENCRYPTION_KEY) return json({error:"demo_credentials_encryption_not_configured"},503);
  let body: any;
  try {
    const raw = await readLimited(req,4096);
    if (raw === null) return json({error:"request_too_large"},413);
    body = JSON.parse(raw);
  } catch { return json({error:"invalid_request"},400); }
  const apiKey = body?.apiKey, apiSecret = body?.apiSecret;
  if (typeof apiKey !== "string" || typeof apiSecret !== "string" ||
      apiKey.length < 8 || apiKey.length > 256 || apiSecret.length < 16 || apiSecret.length > 256) {
    return json({error:"invalid_demo_credentials"},400);
  }
  try {
    const credentials = {apiKey,apiSecret};
    const permissions = await readBybitPermissions(credentials);
    const wallet = await bybitGet(credentials,"/v5/account/wallet-balance",{accountType:"UNIFIED"});
    const encrypted = await encryptCredentials(env,credentials);
    const key = await ownerKey(env);
    await env.AUTH_DB.prepare("INSERT INTO demo_exchange_credentials(owner_key,iv,ciphertext,updated_at) VALUES(?1,?2,?3,?4) ON CONFLICT(owner_key) DO UPDATE SET iv=excluded.iv,ciphertext=excluded.ciphertext,updated_at=excluded.updated_at")
      .bind(key,encrypted.iv,encrypted.ciphertext,Math.floor(Date.now()/1000)).run();
    const account = wallet.result?.list?.[0] ?? {};
    return json({connected:true,exchange:"Bybit Demo",permissions,account:{totalEquity:String(account.totalEquity ?? "0"),totalWalletBalance:String(account.totalWalletBalance ?? "0"),accountType:String(account.accountType ?? "UNIFIED")}},200);
  } catch (error) {
    const message = error instanceof Error ? error.message : "demo_connection_failed";
    if (message === "demo_credentials_encryption_not_configured" || message === "demo_credentials_encryption_key_invalid") return json({error:message},503);
    const permissionErrors = new Set(["bybit_api_key_read_only", "bybit_api_trade_permission_missing", "bybit_api_key_has_asset_transfer_permissions"]);
    if (permissionErrors.has(message)) return json({error:message},403);
    return json({error:message.startsWith("bybit_api_") ? "bybit_rejected_credentials_or_permissions" : "demo_connection_failed"},502);
  }
}
async function handleDemoAccount(env: Env): Promise<Response> {
  try {
    const credentials = await loadStoredDemo(env);
    if (!credentials) return json({connected:false},404);
    const [wallet,positions,spotOrders,linearOrders,permissions] = await Promise.all([
      bybitGet(credentials,"/v5/account/wallet-balance",{accountType:"UNIFIED"}),
      bybitGet(credentials,"/v5/position/list",{category:"linear",settleCoin:"USDT"}),
      bybitGet(credentials,"/v5/order/realtime",{category:"spot",openOnly:"0",limit:"50"}),
      bybitGet(credentials,"/v5/order/realtime",{category:"linear",openOnly:"0",limit:"50"}),
      readBybitPermissions(credentials)
    ]);
    const account = wallet.result?.list?.[0] ?? {};
    const coins = Array.isArray(account.coin) ? account.coin : [];
    const positionsRows = Array.isArray(positions.result?.list) ? positions.result.list : [];
    const orderRows = [...(spotOrders.result?.list ?? []),...(linearOrders.result?.list ?? [])];
    return json({
      connected:true,
      permissions,
      account:{totalEquity:String(account.totalEquity ?? "0"),totalWalletBalance:String(account.totalWalletBalance ?? "0"),
        coins:coins.slice(0,30).map((coin:any)=>({coin:String(coin.coin ?? ""),walletBalance:String(coin.walletBalance ?? "0")}))},
      positions:positionsRows.slice(0,50).map((p:any)=>({symbol:String(p.symbol ?? ""),side:String(p.side ?? ""),size:String(p.size ?? "0"),unrealisedPnl:String(p.unrealisedPnl ?? "0")})),
      openOrders:orderRows.slice(0,50).map((o:any)=>({symbol:String(o.symbol ?? ""),side:String(o.side ?? ""),orderType:String(o.orderType ?? ""),qty:String(o.qty ?? "0"),price:String(o.price ?? "0"),orderStatus:String(o.orderStatus ?? "")}))
    });
  } catch {
    return json({error:"demo_account_read_failed"},502);
  }
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url), path = url.pathname;
    if (path.startsWith("/api/demo/")) {
      const secret = env.APP_ACCESS_PASSWORD;
      if (!secret || secret.length < 16 || !env.AUTH_DB) return secure(json({error:"authentication_not_configured"},503));
      if (!(await validSession(req,secret))) return secure(json({error:"unauthorized"},401));
      if (path === "/api/demo/connect") {
        if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
        return secure(await handleDemoConnect(req,url,env));
      }
      if (path === "/api/demo/account") {
        if (req.method !== "GET") return secure(json({error:"method_not_allowed"},405,{Allow:"GET"}));
        return secure(await handleDemoAccount(env));
      }
      if (path === "/api/demo/disconnect") {
        if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
        if (req.headers.get("Origin") !== url.origin) return secure(json({error:"origin_not_allowed"},403));
        await env.AUTH_DB.prepare("DELETE FROM demo_exchange_credentials WHERE owner_key=?1").bind(await ownerKey(env)).run();
        return secure(json({connected:false}));
      }
      return secure(json({error:"not_found"},404));
    }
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
      if (path === "/api/health") {
        let demoConnected = false;
        let engine: {ready?: boolean; engine?: string; strategy?: string} = {};
        try { demoConnected = Boolean(await env.AUTH_DB.prepare("SELECT owner_key FROM demo_exchange_credentials WHERE owner_key=?1").bind(await ownerKey(env)).first()); } catch {}
        try { engine = await env.PYTHON_ENGINE.health(); } catch {}
        const engineReady = engine.ready === true;
        return secure(json({status:"gateway_online",trading_engine:engineReady ? "connected" : "unavailable",engine_version:engine.engine ?? null,strategy:engine.strategy ?? null,demo_exchange:demoConnected ? "connected" : "not_connected",demo_trading:demoConnected,execution:"stopped"}));
      }
      return secure(json({error:"not_found"},404));
    }
    if (req.method !== "GET" && req.method !== "HEAD") return secure(json({error:"method_not_allowed"},405));
    return secure(await env.ASSETS.fetch(req));
  }
};