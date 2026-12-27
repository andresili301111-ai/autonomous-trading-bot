import { isTelegramOwnerPrivateMessage } from "./telegram_auth.ts";
import { DurableObject } from "cloudflare:workers";
import { hasForeignProtectionOrders, hasProtectionShortfall, orderFailureDisposition } from "./order_safety.ts";
import { hasSpotTradePermission, isDemoPermissionLookupUnavailable, hasBaseInventoryShortfall, hasMaterialExternalBaseInventory } from "./demo_capabilities.ts";
import { maxSpotEntryQtyWithMarketProtection, sizeSpotLimitQtyAtAsk } from "./spot_sizing.ts";
import { decodeEncryptionKeyBytes } from "./encryption_key.ts";
import { formatBybitApiFailure, formatBybitHttpFailure, isBybitGeoBlockedError } from "./bybit_http.ts";

interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  AUTH_DB: { prepare(sql: string): { bind(...values: unknown[]): { first<T>(): Promise<T | null>; run(): Promise<unknown> } } };
  APP_ACCESS_PASSWORD?: string;
  OWNER_EMAIL?: string;
  TELEGRAM_BOT_TOKEN?: string;
  TELEGRAM_WEBHOOK_SECRET?: string;
  TELEGRAM_ALLOWED_USER_ID?: string;
  DEMO_CREDENTIALS_ENCRYPTION_KEY?: string;
  PYTHON_ENGINE: { health(): Promise<{ready?: boolean; engine?: string; strategy?: string}>; evaluate(payload: Record<string, unknown>): Promise<Record<string, unknown>> };
  BOT_CONTROLLER: { idFromName(name: string): unknown; get(id: unknown): {
    saveDemoCredentials(ownerKey: string, iv: string, ciphertext: string, updatedAt: number): Promise<void>;
    removeDemoCredentials(ownerKey: string): Promise<void>;
    configure(config?: Record<string, unknown>): Promise<Record<string, unknown>>;
    start(config?: Record<string, unknown>): Promise<Record<string, unknown>>;
    stop(): Promise<Record<string, unknown>>;
    status(): Promise<Record<string, unknown>>;
    journal(limit?: number): Promise<Record<string, unknown>>;
    cancelOrder(clientOrderId: string): Promise<Record<string, unknown>>;
    reconcile(): Promise<Record<string, unknown>>;
  } };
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
type BybitEnvelope = { retCode?: number; retMsg?: string; retExtInfo?: unknown; result?: any };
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
  const raw = decodeEncryptionKeyBytes(encoded);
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
async function bybitHttpFailure(response: Response): Promise<Error> {
  const raw = await response.text().catch(() => "");
  let body = raw;
  try {
    const parsed = JSON.parse(raw) as BybitEnvelope & { message?: string; error?: string };
    body = String(parsed.retMsg ?? parsed.message ?? parsed.error ?? raw);
  } catch {
    // Keep upstream text for the shared sanitizer.
  }
  const diagnostics = {
    status: response.status,
    body,
    cfRay: response.headers.get("cf-ray"),
    server: response.headers.get("server"),
    contentType: response.headers.get("content-type")
  };
  let message = formatBybitHttpFailure(diagnostics);
  if (isBybitGeoBlockedError(message)) {
    // Probe only after a CloudFront country block. This is the IP observed by
    // the echo service and may differ from destination-specific routing.
    let observedEgressIp: string | null = null;
    try {
      const probe = await fetch("https://checkip.amazonaws.com/", {
        headers: { "Accept": "text/plain" },
        signal: AbortSignal.timeout(3000)
      });
      if (probe.ok) {
        const candidate = (await probe.text()).trim();
        if (candidate.length <= 64 && /^[0-9a-fA-F:.]+$/.test(candidate)) observedEgressIp = candidate;
      }
    } catch {
      // Preserve the exchange error if the diagnostic probe is unavailable.
    }
    message = formatBybitHttpFailure({ ...diagnostics, observedEgressIp });
  }
  return new Error(message);
}
async function bybitGet(credentials: DemoCredentials, path: string, params: Record<string,string>): Promise<BybitEnvelope> {
  const timestamp = String(Date.now());
  const recvWindow = "5000";
  const query = new URLSearchParams(Object.entries(params).sort(([a],[b]) => a.localeCompare(b))).toString();
  const signature = hex(await mac(credentials.apiSecret, timestamp + credentials.apiKey + recvWindow + query));
  let response: Response;
  try {
    response = await fetch("https://api-demo.bybit.com" + path + (query ? "?" + query : ""), {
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
  } catch (error) {
    const name = error instanceof Error ? error.name : "";
    throw new Error(name === "TimeoutError" ? "bybit_network_timeout" : "bybit_network_unreachable");
  }
  if (!response.ok) throw await bybitHttpFailure(response);
  const data = await response.json() as BybitEnvelope;
  if (data.retCode !== 0) throw new Error(formatBybitApiFailure(data.retCode, data.retMsg, data.retExtInfo));
  return data;
}
type BybitPermissions = { spotTrade: boolean | null; contractTrade: boolean | null; verified: boolean };
async function readBybitPermissions(credentials: DemoCredentials): Promise<BybitPermissions> {
  let response: BybitEnvelope;
  try {
    response = await bybitGet(credentials, "/v5/user/query-api", {});
  } catch (error) {
    // Bybit's Demo endpoint allowlist does not include the User API category.
    // 10005 here is an unavailable permission-inspection endpoint, not proof
    // that the account's Spot order permission is missing. Order submission
    // remains protected by Bybit's own permission enforcement.
    if (isDemoPermissionLookupUnavailable(error)) {
      return { spotTrade: null, contractTrade: null, verified: false };
    }
    throw error;
  }
  const info = response.result ?? {};
  if (Number(info.readOnly) !== 0) throw new Error("bybit_api_key_read_only");
  const permissions = info.permissions ?? {};
  const spotTrade = hasSpotTradePermission(permissions);
  const contractTrade = Array.isArray(permissions.ContractTrade) && permissions.ContractTrade.includes("Order");
  if (!spotTrade) throw new Error("bybit_api_spot_trade_permission_missing");
  return { spotTrade, contractTrade, verified: true };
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
    const controller = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(key));
    await controller.saveDemoCredentials(key, encrypted.iv, encrypted.ciphertext, Math.floor(Date.now()/1000));
    const account = wallet.result?.list?.[0] ?? {};
    return json({connected:true,exchange:"Bybit Demo",permissions,account:{totalEquity:String(account.totalEquity ?? "0"),totalWalletBalance:String(account.totalWalletBalance ?? "0"),accountType:String(account.accountType ?? "UNIFIED")}},200);
  } catch (error) {
    const message = error instanceof Error ? error.message : "demo_connection_failed";
    if (message === "demo_credentials_encryption_not_configured" || message === "demo_credentials_encryption_key_encoding_invalid" || message === "demo_credentials_encryption_key_length_invalid") return json({error:message},503);
    const permissionErrors = new Set(["bybit_api_key_read_only", "bybit_api_trade_permission_missing", "bybit_api_spot_trade_permission_missing", "bybit_api_key_has_asset_transfer_permissions"]);
    if (permissionErrors.has(message)) return json({error:message},403);
    if (message.includes("before changing credentials")) return json({error:message},409);
    if (message.startsWith("bybit_geo_blocked:") || /^bybit_http_(403|429|451|5\d\d)(?::|$)/.test(message) ||
        /^bybit_api_\d+$/.test(message) ||
        message === "bybit_network_timeout" || message === "bybit_network_unreachable") {
      return json({error:message},502);
    }
    return json({error:"demo_connection_failed"},502);
  }
}
async function handleDemoAccount(env: Env): Promise<Response> {
  try {
    const credentials = await loadStoredDemo(env);
    if (!credentials) return json({connected:false},404);

    const refreshWarnings: {endpoint:string;reason:string}[] = [];
    const optionalRead = async <T>(endpoint:string, request:Promise<T>, fallback:T): Promise<T> => {
      try { return await request; }
      catch (error) {
        refreshWarnings.push({
          endpoint,
          reason:error instanceof Error ? error.message : "bybit_request_failed"
        });
        return fallback;
      }
    };
    const emptyList: BybitEnvelope = {result:{list:[]}};
    // The wallet is essential. Positions, order categories and permission metadata
    // are supplementary and must not hide a successfully refreshed balance.
    const [wallet,positions,spotOrders,spotOcoOrders,spotTpslOrders,linearOrders,permissions] = await Promise.all([
      bybitGet(credentials,"/v5/account/wallet-balance",{accountType:"UNIFIED"}),
      optionalRead("linear_positions",bybitGet(credentials,"/v5/position/list",{category:"linear",settleCoin:"USDT"}),emptyList),
      optionalRead("spot_orders",bybitGet(credentials,"/v5/order/realtime",{category:"spot",openOnly:"0",orderFilter:"Order",limit:"50"}),emptyList),
      optionalRead("spot_oco_orders",bybitGet(credentials,"/v5/order/realtime",{category:"spot",orderFilter:"OcoOrder",limit:"50"}),emptyList),
      optionalRead("spot_tpsl_orders",bybitGet(credentials,"/v5/order/realtime",{category:"spot",orderFilter:"tpslOrder",limit:"50"}),emptyList),
      optionalRead("linear_orders",bybitGet(credentials,"/v5/order/realtime",{category:"linear",settleCoin:"USDT",openOnly:"0",orderFilter:"Order",limit:"50"}),emptyList),
      optionalRead("permissions",readBybitPermissions(credentials),{spotTrade:null,contractTrade:null,verified:false} as BybitPermissions)
    ]);
    const account = wallet.result?.list?.[0] ?? {};
    const coins = Array.isArray(account.coin) ? account.coin : [];
    const positionsRows = Array.isArray(positions.result?.list) ? positions.result.list : [];
    const orderRows = [...(spotOrders.result?.list ?? []),...(spotOcoOrders.result?.list ?? []),...(spotTpslOrders.result?.list ?? []),...(linearOrders.result?.list ?? [])];
    return json({
      connected:true,
      permissions,
      refreshWarnings,
      account:{totalEquity:String(account.totalEquity ?? "0"),totalWalletBalance:String(account.totalWalletBalance ?? "0"),
        coins:coins.slice(0,30).map((coin:any)=>({coin:String(coin.coin ?? ""),walletBalance:String(coin.walletBalance ?? "0")}))},
      positions:positionsRows.slice(0,50).map((p:any)=>({symbol:String(p.symbol ?? ""),side:String(p.side ?? ""),size:String(p.size ?? "0"),unrealisedPnl:String(p.unrealisedPnl ?? "0")})),
      openOrders:orderRows.slice(0,50).map((o:any)=>({symbol:String(o.symbol ?? ""),side:String(o.side ?? ""),orderType:String(o.orderType ?? ""),qty:String(o.qty ?? "0"),price:String(o.price ?? "0"),orderStatus:String(o.orderStatus ?? "")}))
    });
  } catch (error) {
    const reason = error instanceof Error ? error.message : "demo_account_read_failed";
    return json({error:"demo_account_read_failed",reason},502);
  }
}


class BybitApiRejection extends Error {
  code: number;
  endpoint: string;
  details: string;
  constructor(code: number, message: string, endpoint: string, details = "") {
    super(message);
    this.code = code;
    this.endpoint = endpoint;
    this.details = details;
  }
}
async function bybitPost(credentials: DemoCredentials, path: string, body: Record<string, unknown>): Promise<BybitEnvelope> {
  const timestamp = String(Date.now());
  const recvWindow = "5000";
  const payload = JSON.stringify(body);
  const signature = hex(await mac(credentials.apiSecret, timestamp + credentials.apiKey + recvWindow + payload));
  const response = await fetch("https://api-demo.bybit.com" + path, {
    method: "POST",
    headers: {
      "X-BAPI-API-KEY": credentials.apiKey,
      "X-BAPI-TIMESTAMP": timestamp,
      "X-BAPI-RECV-WINDOW": recvWindow,
      "X-BAPI-SIGN": signature,
      "Content-Type": "application/json",
      "Accept": "application/json"
    },
    body: payload,
    signal: AbortSignal.timeout(10000)
  });
  if (!response.ok) throw await bybitHttpFailure(response);
  const data = await response.json() as BybitEnvelope;
  if (data.retCode !== 0) {
    const details = data.retExtInfo == null ? "" : JSON.stringify(data.retExtInfo);
    throw new BybitApiRejection(
      Number(data.retCode ?? -1),
      String(data.retMsg ?? "Bybit rejected request"),
      path,
      details
    );
  }
  return data;
}
async function bybitGetAll(credentials: DemoCredentials, path: string, params: Record<string,string>): Promise<any[]> {
  const all: any[] = [];
  let cursor = "";
  for (let page = 0; page < 10; page++) {
    const query = {...params};
    if (cursor) query.cursor = cursor;
    const response = await bybitGet(credentials, path, query);
    const list = Array.isArray(response.result?.list) ? response.result.list : [];
    all.push(...list);
    const next = String(response.result?.nextPageCursor ?? "");
    if (!next) return all;
    if (next === cursor) throw new Error("Bybit execution pagination cursor did not advance");
    cursor = next;
  }
  throw new Error("Bybit execution history exceeded the safe pagination limit");
}
async function bybitFindProtectionOrder(credentials: DemoCredentials, symbol: string, orderId: string): Promise<any | null> {
  for (const filter of ["OcoOrder", "tpslOrder"]) {
    const realtime = await bybitGet(credentials, "/v5/order/realtime", {
      category:"spot", symbol, orderId, orderFilter:filter
    });
    const found = realtime.result?.list?.[0];
    if (found) return found;
  }
  const history = await bybitGet(credentials, "/v5/order/history", {
    category:"spot", symbol, orderId, limit:"10"
  });
  const found = history.result?.list?.[0];
  if (found) return found;
  for (const orderStatus of ["Cancelled,Deactivated,Rejected", "PartiallyFilledCanceled"]) {
    const terminal = await bybitGet(credentials, "/v5/order/history", {
      category:"spot", symbol, orderId, orderStatus, limit:"10"
    });
    const match = terminal.result?.list?.[0];
    if (match) return match;
  }
  return null;
}
async function bybitPublicGet(path: string, params: Record<string, string>): Promise<BybitEnvelope> {
  const query = new URLSearchParams(Object.entries(params).sort(([a],[b]) => a.localeCompare(b))).toString();
  const response = await fetch("https://api-demo.bybit.com" + path + (query ? "?" + query : ""), {
    method: "GET", headers: { "Accept": "application/json" }, signal: AbortSignal.timeout(10000)
  });
  if (!response.ok) throw new Error("bybit_http_" + response.status);
  const data = await response.json() as BybitEnvelope;
  if (data.retCode !== 0) throw new BybitApiRejection(Number(data.retCode ?? -1), String(data.retMsg ?? "Bybit rejected market-data request"));
  return data;
}

const DECIMAL_SCALE = 10n ** 18n;
function decimalUnits(value: unknown): bigint {
  const raw = String(value ?? "0").trim();
  const match = /^(-?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(raw);
  if (!match) throw new Error("Invalid decimal value in exchange accounting");
  const fraction = match[3] ?? "";
  const exponent = Number(match[4] ?? "0");
  if (!Number.isSafeInteger(exponent) || Math.abs(exponent) > 30) throw new Error("Decimal exponent is out of range");
  const digits = BigInt(match[2] + fraction);
  const shift = 18 + exponent - fraction.length;
  let magnitude: bigint;
  if (shift >= 0) {
    magnitude = digits * (10n ** BigInt(shift));
  } else {
    const divisor = 10n ** BigInt(-shift);
    if (digits % divisor !== 0n) throw new Error("Exchange decimal exceeds supported precision");
    magnitude = digits / divisor;
  }
  return match[1] === "-" ? -magnitude : magnitude;
}
function multiplyUnits(left: bigint, right: bigint): bigint {
  return left * right / DECIMAL_SCALE;
}
function formatUnits(value: bigint): string {
  const negative = value < 0n;
  const absolute = negative ? -value : value;
  const whole = absolute / DECIMAL_SCALE;
  const fraction = (absolute % DECIMAL_SCALE).toString().padStart(18, "0").replace(/0+$/, "");
  return (negative ? "-" : "") + whole.toString() + (fraction ? "." + fraction : "");
}

type BotRuntimeRow = {
  id: number; enabled: number; generation: number; test_order_requested: number; test_order_requested_at: number | null; status: string; symbol: string; order_notional: string;
  started_at: number | null; updated_at: number; last_tick_at: number | null;
  last_error: string | null; reconciliation_hold: number; daily_date: string | null;
  daily_start_equity: string | null; peak_equity: string | null; account_json: string | null;
};
type BotOrderRow = {
  client_order_id: string; order_id: string | null; symbol: string; side: string;
  quantity: string; status: string; created_at: number; updated_at: number;
  stop_loss: string | null; take_profit: string | null; protection_order_ids: string; protection_qty: string; fills_synced: number; filled_quantity: string; average_price: string | null; error: string | null;
};
type BotAccountingRow = {
  net_qty: string; cost_basis: string; realized_pnl: string; fees_json: string; pnl_complete: number;
};

export class BotController extends DurableObject<Env> {
  private ready: Promise<void>;
  private executionQueue: Promise<void> = Promise.resolve();
  private async withExecutionLock<T>(operation: () => Promise<T>): Promise<T> {
    const previous = this.executionQueue;
    let release!: () => void;
    this.executionQueue = new Promise<void>(resolve => { release = resolve; });
    await previous;
    try { return await operation(); } finally { release(); }
  }
  constructor(ctx: any, env: Env) {
    super(ctx, env);
    this.ready = ctx.blockConcurrencyWhile(async () => {
      const sql = ctx.storage.sql;
      sql.exec("CREATE TABLE IF NOT EXISTS bot_runtime (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0, generation INTEGER NOT NULL DEFAULT 0, test_order_requested INTEGER NOT NULL DEFAULT 0, test_order_requested_at INTEGER, status TEXT NOT NULL DEFAULT 'stopped', symbol TEXT NOT NULL DEFAULT 'BTCUSDT', order_notional TEXT NOT NULL DEFAULT '10', started_at INTEGER, updated_at INTEGER NOT NULL, last_tick_at INTEGER, last_error TEXT, reconciliation_hold INTEGER NOT NULL DEFAULT 0, daily_date TEXT, daily_start_equity TEXT, peak_equity TEXT, account_json TEXT)");
      sql.exec("CREATE TABLE IF NOT EXISTS bot_orders (client_order_id TEXT PRIMARY KEY, order_id TEXT, symbol TEXT NOT NULL, side TEXT NOT NULL, quantity TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, stop_loss TEXT, take_profit TEXT, protection_order_ids TEXT NOT NULL DEFAULT '[]', protection_qty TEXT NOT NULL DEFAULT '0', fills_synced INTEGER NOT NULL DEFAULT 0, filled_quantity TEXT NOT NULL DEFAULT '0', average_price TEXT, error TEXT)");
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN take_profit TEXT"); } catch {}
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN protection_order_ids TEXT NOT NULL DEFAULT '[]'"); } catch {}
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN fills_synced INTEGER NOT NULL DEFAULT 0"); } catch {}
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN protection_qty TEXT NOT NULL DEFAULT '0'"); } catch {}
      try { sql.exec("ALTER TABLE bot_runtime ADD COLUMN generation INTEGER NOT NULL DEFAULT 0"); } catch {}
      try { sql.exec("ALTER TABLE bot_runtime ADD COLUMN test_order_requested INTEGER NOT NULL DEFAULT 0"); } catch {}
      try { sql.exec("ALTER TABLE bot_runtime ADD COLUMN test_order_requested_at INTEGER"); } catch {}
      sql.exec("CREATE TABLE IF NOT EXISTS bot_fills (exec_id TEXT PRIMARY KEY, client_order_id TEXT NOT NULL, order_id TEXT, symbol TEXT NOT NULL, side TEXT NOT NULL, quantity TEXT NOT NULL, price TEXT NOT NULL, value TEXT NOT NULL, fee TEXT NOT NULL, fee_currency TEXT NOT NULL, exec_time INTEGER NOT NULL)");
      sql.exec("CREATE TABLE IF NOT EXISTS bot_events (id INTEGER PRIMARY KEY AUTOINCREMENT, event_type TEXT NOT NULL, message TEXT NOT NULL, payload TEXT NOT NULL, created_at INTEGER NOT NULL)");
      sql.exec("CREATE TABLE IF NOT EXISTS bot_accounting (id INTEGER PRIMARY KEY CHECK(id=1), net_qty TEXT NOT NULL DEFAULT '0', cost_basis TEXT NOT NULL DEFAULT '0', realized_pnl TEXT NOT NULL DEFAULT '0', fees_json TEXT NOT NULL DEFAULT '{}', pnl_complete INTEGER NOT NULL DEFAULT 1)");
      sql.exec("INSERT OR IGNORE INTO bot_runtime (id, updated_at) VALUES (1, ?)", Date.now());
      sql.exec("INSERT OR IGNORE INTO bot_accounting (id) VALUES (1)");
    });
  }
  private rows<T>(query: string, ...args: unknown[]): T[] {
    return this.ctx.storage.sql.exec(query, ...args).toArray() as T[];
  }
  private runtime(): BotRuntimeRow { return this.rows<BotRuntimeRow>("SELECT * FROM bot_runtime WHERE id=1")[0]; }
  private assertCredentialsCanChangeUnlocked(): void {
    const state = this.runtime();
    const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
    const protectedOrders = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids != '[]'")[0]?.count ?? 0;
    if (state.enabled === 1 || state.reconciliation_hold === 1 || active > 0 || protectedOrders > 0 || decimalUnits(this.accounting().net_qty) > 0n) {
      throw new Error("Stop and reconcile the Demo bot, close its managed position and finish its protective OCO orders before changing credentials");
    }
  }
  async saveDemoCredentials(owner: string, iv: string, ciphertext: string, updatedAt: number): Promise<void> {
    await this.ready;
    await this.withExecutionLock(async () => {
      this.assertCredentialsCanChangeUnlocked();
      await this.env.AUTH_DB.prepare("INSERT INTO demo_exchange_credentials(owner_key,iv,ciphertext,updated_at) VALUES(?1,?2,?3,?4) ON CONFLICT(owner_key) DO UPDATE SET iv=excluded.iv,ciphertext=excluded.ciphertext,updated_at=excluded.updated_at")
        .bind(owner,iv,ciphertext,updatedAt).run();
    });
  }
  async removeDemoCredentials(owner: string): Promise<void> {
    await this.ready;
    await this.withExecutionLock(async () => {
      this.assertCredentialsCanChangeUnlocked();
      await this.env.AUTH_DB.prepare("DELETE FROM demo_exchange_credentials WHERE owner_key=?1").bind(owner).run();
    });
  }
  private accounting(): BotAccountingRow { return this.rows<BotAccountingRow>("SELECT * FROM bot_accounting WHERE id=1")[0]; }
  private log(type: string, message: string, payload: unknown = {}): void {
    this.ctx.storage.sql.exec("INSERT INTO bot_events (event_type,message,payload,created_at) VALUES (?,?,?,?)",
      type, message.slice(0, 500), JSON.stringify(payload).slice(0, 8000), Date.now());
  }
  private hold(message: string): void {
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET enabled=0,test_order_requested=0,test_order_requested_at=NULL,status='reconciliation_hold',reconciliation_hold=1,last_error=?,updated_at=? WHERE id=1",
      message.slice(0, 500), Date.now());
    this.log("safety_hold", message);
  }
  async status(): Promise<Record<string, unknown>> {
    await this.ready;
    const state = this.runtime();
    const accounting = this.accounting();
    let account: Record<string, unknown> = {};
    try { account = state.account_json ? JSON.parse(state.account_json) as Record<string, unknown> : {}; } catch {}
    const mark = account.mark_price == null ? 0n : decimalUnits(account.mark_price);
    const netQty = decimalUnits(accounting.net_qty);
    const costBasis = decimalUnits(accounting.cost_basis);
    const unrealized = mark > 0n ? multiplyUnits(mark, netQty) - costBasis : 0n;
    return {
      running: state.enabled === 1,
      test_order_requested: state.test_order_requested === 1,
      status: state.status,
      symbol: state.symbol,
      order_notional_usdt: state.order_notional,
      reconciliation_hold: state.reconciliation_hold === 1,
      last_error: state.last_error,
      last_tick_at: state.last_tick_at,
      account,
      trading: {
        position_qty: accounting.net_qty,
        realized_pnl_quote: accounting.realized_pnl,
        unrealized_pnl_quote: formatUnits(unrealized),
        total_pnl_quote: formatUnits(decimalUnits(accounting.realized_pnl) + unrealized),
        fees_by_currency: JSON.parse(accounting.fees_json || "{}"),
        pnl_complete: accounting.pnl_complete === 1
      }
    };
  }
  async journal(limit = 50): Promise<Record<string, unknown>> {
    await this.ready;
    const safeLimit = Math.max(1, Math.min(100, Math.floor(Number(limit) || 50)));
    return {
      orders: this.rows<BotOrderRow>("SELECT * FROM bot_orders ORDER BY created_at DESC LIMIT ?", safeLimit),
      fills: this.rows("SELECT * FROM bot_fills ORDER BY exec_time DESC LIMIT ?", safeLimit),
      events: this.rows("SELECT * FROM bot_events ORDER BY id DESC LIMIT ?", safeLimit)
    };
  }
  async requestTestOrder(): Promise<Record<string, unknown>> {
    await this.ready;
    return this.withExecutionLock(async () => {
      const state = this.runtime();
      if (state.enabled !== 1 || state.status !== "running") {
        throw new Error("Start the Demo strategy before requesting a test order");
      }
      if (state.reconciliation_hold === 1) throw new Error("Trading is held until the Demo state is reconciled");
      if (state.test_order_requested === 1) throw new Error("A Demo test order is already queued");
      const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
      const protectedOrders = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]'")[0]?.count ?? 0;
      if (active > 0 || protectedOrders > 0 || decimalUnits(this.accounting().net_qty) > 0n) {
        throw new Error("A test entry requires no active order, managed position or protective order");
      }
      const updated = this.rows<{id:number}>(
        "UPDATE bot_runtime SET test_order_requested=1,test_order_requested_at=?,updated_at=? WHERE id=1 AND enabled=1 AND reconciliation_hold=0 AND test_order_requested=0 RETURNING id",
        Date.now(), Date.now()
      );
      if (!updated.length) throw new Error("Demo strategy state changed; test order was not queued");
      this.log("demo_test_order_requested", "User explicitly confirmed a one-shot Demo test entry", {
        symbol:state.symbol, order_notional_usdt:state.order_notional
      });
      return {accepted:true,queued:true,symbol:state.symbol,order_notional_usdt:state.order_notional};
    });
  }
  async configure(config: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    await this.ready;
    return this.withExecutionLock(async () => {
      const state = this.runtime();
      if (state.enabled !== 0 || state.status !== "stopped" || state.reconciliation_hold !== 0) {
        throw new Error("Stop and reconcile the Demo bot before changing its pair or order budget");
      }
      const symbol = String(config.symbol ?? state.symbol).trim().toUpperCase();
      if (!/^[A-Z0-9]{5,20}$/.test(symbol) || !symbol.endsWith("USDT")) {
        throw new Error("Use a valid USDT-quoted Spot symbol");
      }
      const rawNotional = String(config.order_notional_usdt ?? state.order_notional);
      if (!/^\d{1,3}(\.\d{1,2})?$/.test(rawNotional)) {
        throw new Error("Demo order budget must be a decimal amount");
      }
      const notional = Number(rawNotional);
      if (!Number.isFinite(notional) || notional < 5 || notional > 25) {
        throw new Error("Per-order budget must be between 5 and 25 USDT");
      }
      const active = this.rows<{count:number}>(
        "SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)"
      )[0]?.count ?? 0;
      const protectedOrders = this.rows<{count:number}>(
        "SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]'"
      )[0]?.count ?? 0;
      if (active > 0 || protectedOrders > 0 || decimalUnits(this.accounting().net_qty) > 0n) {
        throw new Error("Close the managed position and finish its TP/SL protection before changing settings");
      }
      const market = await bybitPublicGet("/v5/market/instruments-info", {category:"spot",symbol});
      const instrument = market.result?.list?.[0];
      if (!instrument || instrument.status !== "Trading") {
        throw new Error("The requested Spot market is not active on Bybit Demo");
      }
      const updated = this.rows<{id:number}>(
        "UPDATE bot_runtime SET symbol=?,order_notional=?,updated_at=? WHERE id=1 AND enabled=0 AND reconciliation_hold=0 AND status='stopped' RETURNING id",
        symbol, rawNotional, Date.now()
      );
      if (!updated.length) throw new Error("Bot state changed during configuration; try again");
      this.log("configuration_updated", "Demo Spot pair or per-order budget updated", {
        symbol, order_notional_usdt:rawNotional
      });
      return this.status();
    });
  }
  async start(config: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    await this.ready;
    return this.withExecutionLock(async () => {
      const state = this.runtime();
      if (state.enabled === 1 || state.status === "stopping") throw new Error("The Demo bot is already running or stopping");
      if (state.status !== "stopped" || state.reconciliation_hold === 1) throw new Error("Trading is held until the Demo state is reconciled");
      const symbol = String(config.symbol ?? state.symbol ?? "BTCUSDT").trim().toUpperCase();
      if (!/^[A-Z0-9]{5,20}$/.test(symbol) || !symbol.endsWith("USDT")) throw new Error("Use a valid USDT-quoted Spot symbol");
      const outstandingProtection = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids != '[]'")[0]?.count ?? 0;
      if (state.symbol !== symbol && (decimalUnits(this.accounting().net_qty) > 0n || outstandingProtection > 0)) {
        throw new Error("Close the existing managed position and finish its TP/SL lifecycle before changing symbols");
      }
      const rawNotional = String(config.order_notional_usdt ?? state.order_notional ?? "10");
      if (!/^\d{1,3}(\.\d{1,2})?$/.test(rawNotional)) throw new Error("Demo order budget must be a decimal amount");
      const notional = Number(rawNotional);
      if (!Number.isFinite(notional) || notional < 5 || notional > 25) throw new Error("Per-order budget must be between 5 and 25 USDT");
      const credentials = await loadStoredDemo(this.env);
      if (!credentials) throw new Error("Connect a Bybit Demo account first");
      const permissions = await readBybitPermissions(credentials);
      if (permissions.spotTrade === false) throw new Error("This Demo API key has no Spot trade permission");
      await this.reconcileProtectionOrders(credentials);
      if (this.hasUnprotectedInventory()) this.hold("Bot-owned Spot inventory has no verified full-size TP/SL protection");
      if (this.runtime().reconciliation_hold === 1) throw new Error("Existing protective orders require reconciliation before Start");
      const pendingProtection = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]'")[0]?.count ?? 0;
      if ((decimalUnits(this.accounting().net_qty) > 0n || pendingProtection > 0) && state.symbol !== symbol) {
        throw new Error("The previous bot position or its OCO bracket must finish on " + state.symbol + " before changing symbols");
      }
      const [normalOrders, tpslOrders, ocoOrders] = await Promise.all([
        bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol,orderFilter:"Order",limit:"50"}),
        bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol,orderFilter:"tpslOrder",limit:"50"}),
        bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol,orderFilter:"OcoOrder",limit:"50"})
      ]);
      const knownProtection = new Set<string>();
      for (const row of this.rows<{protection_order_ids:string}>("SELECT protection_order_ids FROM bot_orders WHERE symbol=?", symbol)) {
        try { for (const id of JSON.parse(row.protection_order_ids || "[]") as string[]) knownProtection.add(id); } catch {}
      }
      const protectionOrders = [...tpslOrders, ...ocoOrders];
      const foreignTpsl = protectionOrders.some((item:any) => !knownProtection.has(String(item.orderId ?? "")));
      if (normalOrders.length > 0 || foreignTpsl) {
        throw new Error("Close unrelated open Spot orders on this symbol before starting the bot");
      }
      const market = await bybitPublicGet("/v5/market/instruments-info", {category:"spot",symbol});
      const instrument = market.result?.list?.[0];
      if (!instrument || instrument.status !== "Trading") throw new Error("The requested Spot market is not active on Bybit Demo");
      const wallet = await bybitGet(credentials, "/v5/account/wallet-balance", {accountType:"UNIFIED"});
      const account = wallet.result?.list?.[0] ?? {};
      const equityUnits = decimalUnits(account.totalEquity ?? "0");
      if (equityUnits <= 0n) throw new Error("Demo account equity is unavailable");
      const walletCoins = Array.isArray(account.coin) ? account.coin : [];
      const baseCoin = String(instrument.baseCoin ?? symbol.slice(0, -4));
      const exchangeBaseUnits = decimalUnits((walletCoins.find((coin:any) => coin.coin === baseCoin) ?? {}).walletBalance ?? "0");
      const managedBaseUnits = decimalUnits(this.accounting().net_qty);
      if (hasBaseInventoryShortfall(exchangeBaseUnits, managedBaseUnits)) {
        throw new Error("demo_base_inventory_shortfall");
      }
      const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
      if (active > 0) throw new Error("An existing bot order or fill must be reconciled before Start");
      const today = new Date().toISOString().slice(0,10);
      const dailyStartUnits = state.daily_date === today && state.daily_start_equity
        ? decimalUnits(state.daily_start_equity) : equityUnits;
      const previousPeakUnits = state.peak_equity ? decimalUnits(state.peak_equity) : equityUnits;
      const peakUnits = previousPeakUnits > equityUnits ? previousPeakUnits : equityUnits;
      const latest = this.runtime();
      if (latest.enabled !== 0 || latest.reconciliation_hold !== 0 || latest.generation !== state.generation || latest.status !== "stopped") {
        throw new Error("Bot state changed during Start validation; reconcile and try again");
      }
      const started = this.rows<{generation:number}>("UPDATE bot_runtime SET enabled=1,status='running',symbol=?,order_notional=?,started_at=?,updated_at=?,last_error=NULL,daily_date=?,daily_start_equity=?,peak_equity=?,generation=generation+1 WHERE id=1 AND enabled=0 AND reconciliation_hold=0 AND status='stopped' AND generation=? RETURNING generation",
        symbol, rawNotional, Date.now(), Date.now(), today, formatUnits(dailyStartUnits), formatUnits(peakUnits), state.generation);
      if (!started.length) throw new Error("Bot state changed during Start; trading was not enabled");
      this.log("bot_started", "Demo Spot strategy started", {symbol,order_notional_usdt:rawNotional,strategy:"SMA(5/20)"});
      await this.ctx.storage.setAlarm(Date.now() + 1000);
      return this.status();
    });
  }
  async stop(): Promise<Record<string, unknown>> {
    await this.ready;
    return this.withExecutionLock(async () => {
      this.ctx.storage.sql.exec("UPDATE bot_runtime SET enabled=0,test_order_requested=0,test_order_requested_at=NULL,status='stopping',generation=generation+1,updated_at=? WHERE id=1", Date.now());
      await this.ctx.storage.deleteAlarm();
      const credentials = await loadStoredDemo(this.env);
      const active = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested')");
      let failures = 0;
      if (credentials) {
        for (const order of active) {
          try {
            await bybitPost(credentials, "/v5/order/cancel", {category:"spot",symbol:order.symbol,orderLinkId:order.client_order_id});
            this.ctx.storage.sql.exec("UPDATE bot_orders SET status='cancel_requested',updated_at=? WHERE client_order_id=?", Date.now(), order.client_order_id);
          } catch (error) {
            failures++;
            this.ctx.storage.sql.exec("UPDATE bot_orders SET error=?,updated_at=? WHERE client_order_id=?",
              error instanceof Error ? error.message.slice(0,300) : "cancel_failed", Date.now(), order.client_order_id);
          }
        }
      } else if (active.length || decimalUnits(this.accounting().net_qty) > 0n) failures++;
      if (credentials) {
        try { await this.reconcileOrders(credentials); } catch { failures++; }
      }
      const remaining = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested')")[0]?.count ?? 0;
      const unprotected = this.hasUnprotectedInventory();
      if (failures || remaining > 0 || unprotected) {
        this.hold(unprotected
          ? "Bot-owned Spot inventory has no verified full-size TP/SL protection after Stop"
          : "Managed orders are not all confirmed terminal after Stop; reconcile before restarting");
      } else {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET status='stopped',last_error=NULL,updated_at=? WHERE id=1", Date.now());
        this.log("bot_stopped", "New entries disabled; managed orders are terminal and OCO protection remains active");
      }
      const pending = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]' OR (status IN ('filled','cancelled') AND fills_synced=0) OR status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested')")[0]?.count ?? 0;
      if (pending > 0 || decimalUnits(this.accounting().net_qty) > 0n) await this.ctx.storage.setAlarm(Date.now() + 60_000);
      else await this.ctx.storage.deleteAlarm();
      return this.status();
    });
  }
  async cancelOrder(clientOrderId: string): Promise<Record<string, unknown>> {
    await this.ready;
    return this.withExecutionLock(async () => {
      if (!/^[A-Za-z0-9_-]{1,36}$/.test(clientOrderId)) throw new Error("Invalid client order identifier");
      const order = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE client_order_id=?", clientOrderId)[0];
      if (!order) throw new Error("Managed Demo order not found");
      if (!["accepted","open","partially_filled","cancel_requested"].includes(order.status)) throw new Error("Order is not cancellable");
      const credentials = await loadStoredDemo(this.env);
      if (!credentials) throw new Error("Bybit Demo account is not connected");
      await bybitPost(credentials, "/v5/order/cancel", {category:"spot",symbol:order.symbol,orderLinkId:clientOrderId});
      this.ctx.storage.sql.exec("UPDATE bot_orders SET status='cancel_requested',updated_at=? WHERE client_order_id=?", Date.now(), clientOrderId);
      this.log("order_cancel_requested", "Cancel requested for managed Demo order", {client_order_id:clientOrderId});
      await this.reconcileOrder(credentials, clientOrderId);
      await this.reconcileProtectionOrders(credentials);
      if (this.hasUnprotectedInventory()) this.hold("Bot-owned Spot inventory has no verified full-size TP/SL protection after entry cancellation");
      return this.status();
    });
  }
  async reconcile(): Promise<Record<string, unknown>> {
    await this.ready;
    return this.withExecutionLock(async () => {
      const credentials = await loadStoredDemo(this.env);
      if (!credentials) throw new Error("Bybit Demo account is not connected");
      await this.reconcileOrders(credentials);
      const state = this.runtime();
      const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
      const recoverable = String(state.last_error ?? "").includes("submission outcome is ambiguous") ||
        String(state.last_error ?? "").includes("did not return the submitted order") ||
        String(state.last_error ?? "").includes("Managed orders are not all confirmed terminal after Stop");
      const pendingProtection = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]'")[0]?.count ?? 0;
      const lastError = String(state.last_error ?? "");
      const ocoError = lastError.includes("Spot TP/SL OCO orders are terminal") ||
        lastError.includes("managed Spot TP/SL child order is missing");
      const netQty = decimalUnits(this.accounting().net_qty);
      const ocoRecovered = ocoError && pendingProtection === 0 && netQty === 0n;
      const coverageRecovered = lastError.includes("no verified full-size TP/SL protection") &&
        netQty > 0n && !this.hasUnprotectedInventory();
      const coverageClosed = lastError.includes("no verified full-size TP/SL protection") &&
        netQty === 0n && pendingProtection === 0;
      const protectionsVerified = netQty === 0n || (pendingProtection > 0 && !this.hasUnprotectedInventory());
      if (state.reconciliation_hold === 1 && ((recoverable && protectionsVerified) || ocoRecovered || coverageRecovered || coverageClosed) && active === 0) {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET reconciliation_hold=0,status='stopped',last_error=NULL,enabled=0,updated_at=? WHERE id=1", Date.now());
        this.log("reconciliation_cleared", "Exchange orders, fills and protection reconciled; bot remains stopped");
      }
      return this.status();
    });
  }
  async alarm(): Promise<void> {
    await this.ready;
    if (this.runtime().enabled !== 1) {
      await this.withExecutionLock(async () => {
        if (this.runtime().enabled === 1) return;
        const credentials = await loadStoredDemo(this.env);
        if (!credentials) return;
        try { await this.reconcileOrders(credentials); }
        catch (error) {
          this.log("stopped_reconciliation_error", error instanceof Error ? error.message : "unknown_reconciliation_error");
        }
        const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
        const protectedCount = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]'")[0]?.count ?? 0;
        if (active > 0 || protectedCount > 0 || decimalUnits(this.accounting().net_qty) > 0n) {
          await this.ctx.storage.setAlarm(Date.now() + 60_000);
        } else {
          await this.ctx.storage.deleteAlarm();
        }
      });
      return;
    }
    try {
      await this.tick();
    } catch (error) {
      const message = error instanceof Error ? error.message : "unknown_tick_error";
      this.ctx.storage.sql.exec("UPDATE bot_runtime SET status=CASE WHEN reconciliation_hold=1 THEN 'reconciliation_hold' ELSE 'degraded' END,last_error=?,updated_at=? WHERE id=1",
        message.slice(0,500), Date.now());
      this.log("tick_error", message);
    }
    if (this.runtime().enabled === 1) await this.ctx.storage.setAlarm(Date.now() + 60_000);
  }
  private async tick(): Promise<void> {
    let state = this.runtime();
    const generation = state.generation;
    const testOrderRequested = state.test_order_requested === 1;
    if (state.enabled !== 1 || state.reconciliation_hold === 1) return;
    const credentials = await loadStoredDemo(this.env);
    if (!credentials) { this.hold("Demo credentials are missing"); return; }
    await this.reconcileOrders(credentials);
    if (!(await this.assertNoForeignOrders(credentials, state.symbol))) return;
    state = this.runtime();
    if (state.enabled !== 1 || state.reconciliation_hold === 1) return;
    const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested')")[0]?.count ?? 0;
    if (active > 0) return;
    const protectedPositions = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]'")[0]?.count ?? 0;
    if (protectedPositions > 0) return;

    const symbol = state.symbol;
    const [tickerResponse, klineResponse, marketResponse, walletResponse] = await Promise.all([
      bybitPublicGet("/v5/market/tickers", {category:"spot",symbol}),
      bybitPublicGet("/v5/market/kline", {category:"spot",symbol,interval:"1",limit:"100"}),
      bybitPublicGet("/v5/market/instruments-info", {category:"spot",symbol}),
      bybitGet(credentials, "/v5/account/wallet-balance", {accountType:"UNIFIED"})
    ]);
    const ticker = tickerResponse.result?.list?.[0];
    const instrument = marketResponse.result?.list?.[0];
    const account = walletResponse.result?.list?.[0] ?? {};
    if (!ticker || !instrument || instrument.status !== "Trading") throw new Error("Bybit market data or active market metadata is unavailable");
    const markRaw = String(ticker.lastPrice ?? "");
    const askRaw = String(ticker.ask1Price ?? "");
    const markUnits = decimalUnits(markRaw);
    const askUnits = decimalUnits(askRaw);
    const markNumber = Number(markRaw);
    const askNumber = Number(askRaw);
    const marketTimestamp = Number(tickerResponse.time ?? 0);
    if (!Number.isFinite(markNumber) || markNumber <= 0 || markUnits <= 0n ||
        !Number.isFinite(askNumber) || askNumber <= 0 || askUnits <= 0n ||
        !Number.isFinite(marketTimestamp) || marketTimestamp <= 0) {
      throw new Error("Bybit ticker did not provide a valid price and server timestamp");
    }
    const serverNow = Number(klineResponse.time ?? marketTimestamp);
    const rawBars = Array.isArray(klineResponse.result?.list) ? klineResponse.result.list : [];
    const bars = rawBars
      .filter((row:any) => Array.isArray(row) && Number(row[0]) + 60_000 <= serverNow)
      .sort((a:any,b:any) => Number(a[0]) - Number(b[0]))
      .slice(-100)
      .map((row:any) => ({timestamp_ms:Number(row[0]),open:String(row[1]),high:String(row[2]),low:String(row[3]),close:String(row[4]),volume:String(row[5])}));
    const coins = Array.isArray(account.coin) ? account.coin : [];
    const baseCoin = String(instrument.baseCoin ?? symbol.slice(0, -4));
    const quoteCoin = "USDT";
    const baseRow = coins.find((coin:any) => coin.coin === baseCoin) ?? {};
    const quoteRow = coins.find((coin:any) => coin.coin === quoteCoin) ?? {};
    const totalBaseUnits = decimalUnits(baseRow.walletBalance ?? "0");
    const quoteBalanceUnits = decimalUnits(quoteRow.walletBalance ?? "0");
    const lockedQuoteUnits = decimalUnits(quoteRow.locked ?? "0");
    const availableQuoteUnits = quoteBalanceUnits > lockedQuoteUnits ? quoteBalanceUnits - lockedQuoteUnits : 0n;
    const accounting = this.accounting();
    const botQtyUnits = decimalUnits(accounting.net_qty);
    if (botQtyUnits < 0n) { this.hold("Persisted bot inventory is invalid"); return; }
    const lot = instrument.lotSizeFilter ?? {};
    const priceFilter = instrument.priceFilter ?? {};
    const minQtyRaw = String(lot.basePrecision ?? lot.qtyStep ?? "0");
    const minQtyUnits = decimalUnits(minQtyRaw);
    const minNotionalUnits = decimalUnits(lot.minOrderAmt ?? "0");
    const materialExternalBase = hasMaterialExternalBaseInventory(
      totalBaseUnits, botQtyUnits, minQtyUnits, minNotionalUnits, markUnits
    );
    const baseBalanceIsDust = botQtyUnits === 0n && totalBaseUnits > 0n && !materialExternalBase;
    let exposureIncomplete = false;
    let grossExposureUnits = 0n;
    for (const coin of coins) {
      if (coin.coin === "USDT") continue;
      const balanceUnits = decimalUnits(coin.walletBalance ?? "0");
      const valueUnits = decimalUnits(coin.usdValue ?? "0");
      if (balanceUnits > 0n && valueUnits <= 0n && !(coin.coin === baseCoin && baseBalanceIsDust)) {
        exposureIncomplete = true;
      }
      if (valueUnits > 0n) grossExposureUnits += valueUnits;
    }
    if (exposureIncomplete) {
      this.hold("A non-cash wallet asset has no reliable USD value; portfolio exposure cannot be validated");
      return;
    }
    const openPositions = botQtyUnits > 0n || materialExternalBase ? 1 : 0;
    if (botQtyUnits > totalBaseUnits) {
      this.hold("Exchange Spot inventory is below the bot's persisted position; manual reconciliation required");
      return;
    }
    const equityRaw = String(account.totalEquity ?? "0");
    const equityUnits = decimalUnits(equityRaw);
    if (equityUnits <= 0n) throw new Error("Demo equity is unavailable");
    const stateBeforeRisk = this.runtime();
    if (stateBeforeRisk.enabled !== 1 || stateBeforeRisk.reconciliation_hold === 1 || stateBeforeRisk.generation !== generation) return;
    state = stateBeforeRisk;
    const today = new Date().toISOString().slice(0,10);
    let dailyStartUnits = state.daily_start_equity ? decimalUnits(state.daily_start_equity) : equityUnits;
    let peakUnits = state.peak_equity ? decimalUnits(state.peak_equity) : equityUnits;
    if (state.daily_date !== today) dailyStartUnits = equityUnits;
    if (peakUnits < equityUnits) peakUnits = equityUnits;
    const dailyStart = formatUnits(dailyStartUnits);
    const peak = formatUnits(peakUnits);
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET daily_date=?,daily_start_equity=?,peak_equity=?,last_tick_at=?,updated_at=? WHERE id=1",
      today, dailyStart, peak, Date.now(), Date.now());
    const accountSnapshot = {
      updated_at_ms: Date.now(), mark_price: markRaw, equity: equityRaw,
      available_balance: formatUnits(availableQuoteUnits), position_qty: formatUnits(botQtyUnits),
      daily_start_equity: dailyStart, peak_equity: peak,
      gross_exposure: formatUnits(grossExposureUnits), open_positions: openPositions
    };
    const marketSnapshot = {
      active: instrument.status === "Trading",
      qty_step: String(lot.basePrecision ?? lot.qtyStep ?? ""),
      min_qty: String(lot.basePrecision ?? lot.qtyStep ?? ""),
      min_notional: String(lot.minOrderAmt ?? "0"),
      tick_size: String(priceFilter.tickSize ?? "")
    };
    const decision = await this.env.PYTHON_ENGINE.evaluate({
      account_mode:"demo", market_type:"spot", symbol,
      market_data_timestamp_ms:marketTimestamp, market:marketSnapshot,
      bars, account:accountSnapshot, config:{order_notional_usdt:state.order_notional,manual_test_order:testOrderRequested}
    });
    const latestAfterEvaluation = this.runtime();
    if (latestAfterEvaluation.enabled !== 1 || latestAfterEvaluation.reconciliation_hold === 1 || latestAfterEvaluation.generation !== generation) return;
    const accountJson = {
      equity:equityRaw, available_usdt:formatUnits(availableQuoteUnits), mark_price:markRaw,
      base_coin:baseCoin, base_balance:formatUnits(totalBaseUnits), bot_position_qty:accounting.net_qty,
      daily_start_equity:String(dailyStart), peak_equity:String(peak),
      strategy_signal:decision.signal ?? null, strategy_reason:decision.reason ?? null,
      market_timestamp_ms:marketTimestamp, updated_at_ms:Date.now()
    };
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET account_json=?,last_tick_at=?,last_error=NULL,status=?,updated_at=? WHERE id=1 AND enabled=1 AND reconciliation_hold=0 AND generation=?",
      JSON.stringify(accountJson), Date.now(), "running", Date.now(), generation);
    if (decision.allowed !== true) {
      const reason = String(decision.reason ?? "No trade proposal");
      if (testOrderRequested) {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET test_order_requested=0,test_order_requested_at=NULL,updated_at=? WHERE id=1 AND test_order_requested=1", Date.now());
        this.log("demo_test_order_blocked", reason, {symbol,signal:decision.signal ?? null});
      } else {
        this.log("strategy_hold", reason, {signal:decision.signal ?? null});
      }
      return;
    }
    if (decision.symbol !== symbol || decision.signal !== "buy") {
      const reason = String(decision.reason ?? "No supported entry proposal");
      if (testOrderRequested) {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET test_order_requested=0,test_order_requested_at=NULL,updated_at=? WHERE id=1 AND test_order_requested=1", Date.now());
        this.log("demo_test_order_blocked", reason, {symbol,signal:decision.signal ?? null});
      } else {
        this.log("strategy_hold", reason, {signal:decision.signal ?? null});
      }
      return;
    }
    const quantity = String(decision.quantity ?? "");
    const qtyUnits = decimalUnits(quantity);
    if (qtyUnits <= 0n || multiplyUnits(qtyUnits, markUnits) > decimalUnits("25")) {
      this.hold("Python engine proposal exceeded the hard order-size boundary");
      return;
    }
    const barTimestamp = Number(bars[bars.length - 1]?.timestamp_ms ?? 0);
    if (!Number.isFinite(barTimestamp) || barTimestamp <= 0) {
      if (testOrderRequested) {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET test_order_requested=0,test_order_requested_at=NULL,updated_at=? WHERE id=1 AND test_order_requested=1", Date.now());
        this.log("demo_test_order_blocked", "No valid closed candle timestamp for the one-shot test order", {symbol});
      }
      return;
    }
    await this.withExecutionLock(async () => {
      const latestBeforeSubmit = this.runtime();
      if (latestBeforeSubmit.enabled !== 1 || latestBeforeSubmit.reconciliation_hold === 1 || latestBeforeSubmit.generation !== generation) return;
      // Do not let a natural SMA entry race ahead of a newly queued manual test.
      if (latestBeforeSubmit.test_order_requested === 1 && !testOrderRequested) return;
      if (testOrderRequested && latestBeforeSubmit.test_order_requested !== 1) return;
      const pending = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
      const protectedNow = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_order_ids!='[]'")[0]?.count ?? 0;
      if (pending > 0 || protectedNow > 0 || decimalUnits(this.accounting().net_qty) > 0n) return;
      if (!(await this.assertNoForeignOrders(credentials, symbol))) return;
      const [freshWallet, finalTickerResponse] = await Promise.all([
        bybitGet(credentials, "/v5/account/wallet-balance", {accountType:"UNIFIED"}),
        bybitPublicGet("/v5/market/tickers", {category:"spot",symbol})
      ]);
      const finalTicker = finalTickerResponse.result?.list?.[0];
      const finalMarkRaw = String(finalTicker?.lastPrice ?? "");
      const finalAskRaw = String(finalTicker?.ask1Price ?? "");
      const finalMarkUnits = decimalUnits(finalMarkRaw);
      const finalAskUnits = decimalUnits(finalAskRaw);
      const finalMarketTimestamp = Number(finalTickerResponse.time ?? 0);
      if (!Number.isSafeInteger(finalMarketTimestamp) || finalMarketTimestamp < marketTimestamp ||
          finalMarketTimestamp > Date.now() + 1_000 || Date.now() - finalMarketTimestamp > 10_000 ||
          finalMarkUnits <= 0n || finalAskUnits <= 0n) {
        this.hold("Fresh Bybit ticker is unavailable or stale at the final order gate");
        return;
      }
      const freshAccount = freshWallet.result?.list?.[0] ?? {};
      const freshCoins = Array.isArray(freshAccount.coin) ? freshAccount.coin : [];
        const freshBaseUnits = decimalUnits((freshCoins.find((coin:any) => coin.coin === baseCoin) ?? {}).walletBalance ?? "0");
      const freshQuoteRow = freshCoins.find((coin:any) => coin.coin === "USDT") ?? {};
      const freshQuoteBalanceUnits = decimalUnits(freshQuoteRow.walletBalance ?? "0");
      const freshLockedUnits = decimalUnits(freshQuoteRow.locked ?? "0");
      const freshAvailableQuoteUnits = freshQuoteBalanceUnits > freshLockedUnits ? freshQuoteBalanceUnits - freshLockedUnits : 0n;
      const freshEquityUnits = decimalUnits(freshAccount.totalEquity ?? "0");
      const managedBaseUnits = decimalUnits(this.accounting().net_qty);
      if (hasBaseInventoryShortfall(freshBaseUnits, managedBaseUnits)) {
        this.hold("Exchange Spot base balance is below bot-owned inventory; manual reconciliation required");
        return;
      }
      if (freshEquityUnits <= 0n) {
        this.hold("Fresh Demo wallet data is unavailable at the final risk gate");
        return;
      }

    const side = "Buy";
    const testRequestTimestamp = Number(state.test_order_requested_at ?? 0);
    if (testOrderRequested && (!Number.isSafeInteger(testRequestTimestamp) || testRequestTimestamp <= 0)) {
      this.hold("Queued Demo test order is missing its idempotency timestamp");
      return;
    }
    const clientOrderId = "ATB" + symbol.slice(0,8) +
      String(testOrderRequested ? testRequestTimestamp : barTimestamp) + (testOrderRequested ? "T" : "B");
    if (this.rows("SELECT client_order_id FROM bot_orders WHERE client_order_id=?", clientOrderId).length) {
      if (testOrderRequested) {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET test_order_requested=0,test_order_requested_at=NULL,updated_at=? WHERE id=1 AND test_order_requested=1", Date.now());
        this.log("demo_test_order_deduplicated", "Existing order journal entry prevents duplicate Demo test submission", {client_order_id:clientOrderId});
      }
      return;
    }
    if (finalAskUnits <= 0n) throw new Error("Best ask is unavailable");
    const configuredNotionalUnits = decimalUnits(latestBeforeSubmit.order_notional);
    const approvedQuoteUnits = decimalUnits(decision.quote_notional ?? "0");
    const equityBudgetUnits = multiplyUnits(freshEquityUnits, decimalUnits("0.20"));
    const lot = instrument.lotSizeFilter ?? {};
    const qtyStepUnits = decimalUnits(lot.basePrecision ?? lot.qtyStep ?? "0");
    const minQtyUnits = qtyStepUnits;
    const minNotionalUnits = decimalUnits(lot.minOrderAmt ?? "0");
    // The entry is a limit order, but its attached TP/SL exits are market
    // orders. Bybit rejects the parent if it exceeds the market-order cap.
    const maxLimitQtyUnits = decimalUnits(lot.maxLimitOrderQty ?? "0");
    const maxMarketQtyUnits = decimalUnits(lot.maxMarketOrderQty ?? "0");
    const maxQtyUnits = maxSpotEntryQtyWithMarketProtection(maxLimitQtyUnits, maxMarketQtyUnits);
    const maximumNotionalUnits = [decimalUnits("25"), configuredNotionalUnits, approvedQuoteUnits,
      equityBudgetUnits, freshAvailableQuoteUnits]
      .reduce((minimum, value) => value < minimum ? value : minimum);
    if (configuredNotionalUnits <= 0n || approvedQuoteUnits <= 0n || qtyStepUnits <= 0n || maxQtyUnits <= 0n) {
      this.hold("Final Spot order sizing inputs are unavailable");
      return;
    }
    const resizedQtyUnits = sizeSpotLimitQtyAtAsk(
      maximumNotionalUnits, finalAskUnits, qtyStepUnits, minQtyUnits, minNotionalUnits, maxQtyUnits
    );
    const finalQtyUnits = resizedQtyUnits < qtyUnits ? resizedQtyUnits : qtyUnits;
    if (finalQtyUnits <= 0n || finalQtyUnits < minQtyUnits ||
        multiplyUnits(finalQtyUnits, finalAskUnits) < minNotionalUnits) {
      const reason = "Final Ask price leaves no valid Spot quantity above exchange minimums";
      if (testOrderRequested) {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET test_order_requested=0,test_order_requested_at=NULL,updated_at=? WHERE id=1 AND test_order_requested=1", Date.now());
        this.log("demo_test_order_blocked", reason, {symbol,ask:finalAskRaw,approved_quote_notional:formatUnits(maximumNotionalUnits)});
      } else {
        this.log("strategy_hold", reason, {symbol,ask:finalAskRaw,approved_quote_notional:formatUnits(maximumNotionalUnits)});
      }
      return;
    }
    const finalQuantity = formatUnits(finalQtyUnits);
    const limitNotionalUnits = multiplyUnits(finalQtyUnits, finalAskUnits);
    if (limitNotionalUnits > maximumNotionalUnits) {
      this.hold("Final limit quantity would exceed the approved Demo order budget or available balance");
      return;
    }
    const stopLoss = String(decision.stop_loss_price ?? "");
    const stopLossUnits = decimalUnits(stopLoss);
    if (stopLossUnits <= 0n || stopLossUnits >= finalMarkUnits || stopLossUnits >= finalAskUnits) {
      this.hold("Protective Stop Loss failed pre-trade validation");
      return;
    }
    const takeProfit = String(decision.take_profit_price ?? "");
    const takeProfitUnits = decimalUnits(takeProfit);
    if (takeProfitUnits <= finalAskUnits || takeProfitUnits <= finalMarkUnits) {
      this.hold("Protective Take Profit failed pre-trade validation");
      return;
    }
    const orderBody: Record<string, unknown> = {
      category:"spot", symbol, side, orderType:"Limit", qty:finalQuantity,
      price:finalAskRaw, timeInForce:"IOC", orderLinkId:clientOrderId,
      stopLoss, slOrderType:"Market",
      takeProfit, tpOrderType:"Market"
    };
    this.ctx.storage.sql.exec("INSERT INTO bot_orders (client_order_id,symbol,side,quantity,status,created_at,updated_at,stop_loss,take_profit,protection_order_ids,filled_quantity) VALUES (?,?,?,?,'submitting',?,?,?,?, '[]','0')",
      clientOrderId, symbol, side, finalQuantity, Date.now(), Date.now(), side === "Buy" ? String(decision.stop_loss_price) : null, side === "Buy" ? String(decision.take_profit_price) : null);
    if (testOrderRequested) {
      this.ctx.storage.sql.exec("UPDATE bot_runtime SET test_order_requested=0,test_order_requested_at=NULL,updated_at=? WHERE id=1 AND test_order_requested=1", Date.now());
    }
    this.log("order_submitting", testOrderRequested ? "Explicitly confirmed Bybit Demo test order submitted" : "Risk-approved Bybit Demo order submitted", {
      client_order_id:clientOrderId,side,quantity:finalQuantity,symbol,limit_price:finalAskRaw,
      quote_notional:formatUnits(limitNotionalUnits),test_order:testOrderRequested
    });
    let submitAcknowledged = false;
    try {
      const result = await bybitPost(credentials, "/v5/order/create", orderBody);
      const orderId = String(result.result?.orderId ?? "");
      if (!orderId) throw new Error("Bybit acknowledged order without returning orderId");
      this.ctx.storage.sql.exec("UPDATE bot_orders SET order_id=?,status='accepted',updated_at=? WHERE client_order_id=?",
        orderId, Date.now(), clientOrderId);
      submitAcknowledged = true;
      this.log("order_accepted", "Bybit Demo accepted the order; awaiting exchange confirmation", {client_order_id:clientOrderId,order_id:orderId});
      await this.reconcileOrder(credentials, clientOrderId);
    } catch (error) {
      const bybitError = error instanceof BybitApiRejection ? error : null;
      const disposition = orderFailureDisposition(submitAcknowledged, bybitError !== null);
      const errorMessage = bybitError
        ? ("Bybit API " + bybitError.code + " at " + bybitError.endpoint + ": " + bybitError.message +
            (bybitError.details ? " (" + bybitError.details + ")" : "")).slice(0,300)
        : error instanceof Error ? error.message.slice(0,300) : "unknown_submit_outcome";
      if (disposition === "rejected") {
        this.ctx.storage.sql.exec("UPDATE bot_orders SET status='rejected',error=?,updated_at=? WHERE client_order_id=?",
          errorMessage, Date.now(), clientOrderId);
        this.log("order_rejected", errorMessage, {client_order_id:clientOrderId,code:bybitError?.code ?? null});
      } else if (disposition === "unknown") {
        this.ctx.storage.sql.exec("UPDATE bot_orders SET status='unknown',error=?,updated_at=? WHERE client_order_id=?",
          errorMessage, Date.now(), clientOrderId);
        this.hold("Order submission outcome is ambiguous; reconcile by orderLinkId before any retry");
      } else {
        // The create endpoint already acknowledged this order. A failure in
        // follow-up reads must leave it active and block new entries until
        // reconciliation succeeds; never mislabel it as rejected.
        this.ctx.storage.sql.exec("UPDATE bot_orders SET error=?,updated_at=? WHERE client_order_id=?",
          ("Order accepted; reconciliation pending: " + errorMessage).slice(0,300), Date.now(), clientOrderId);
        this.log("order_reconciliation_pending", errorMessage, {client_order_id:clientOrderId});
      }
    }
    });
  }
  private async reconcileOrders(credentials: DemoCredentials): Promise<void> {
    const active = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0) ORDER BY created_at ASC LIMIT 50");
    for (const order of active) await this.reconcileOrder(credentials, order.client_order_id);
    await this.reconcileProtectionOrders(credentials);
    if (this.hasUnprotectedInventory()) this.hold("Bot-owned Spot inventory has no verified full-size TP/SL protection");
  }
  private async reconcileOrder(credentials: DemoCredentials, clientOrderId: string): Promise<void> {
    const local = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE client_order_id=?", clientOrderId)[0];
    if (!local) return;
    let order: any = null;
    const realtime = await bybitGet(credentials, "/v5/order/realtime", {
      category:"spot", symbol:local.symbol, orderLinkId:clientOrderId, openOnly:"0", limit:"50"
    });
    order = realtime.result?.list?.[0] ?? null;
    if (!order) {
      const history = await bybitGet(credentials, "/v5/order/history", {
        category:"spot", symbol:local.symbol, orderLinkId:clientOrderId, limit:"50"
      });
      order = history.result?.list?.[0] ?? null;
      if (!order) {
        for (const orderStatus of ["Cancelled,Rejected,Deactivated", "PartiallyFilledCanceled"]) {
          const terminal = await bybitGet(credentials, "/v5/order/history", {
            category:"spot", symbol:local.symbol, orderLinkId:clientOrderId,
            orderStatus, limit:"50"
          });
          order = terminal.result?.list?.[0] ?? null;
          if (order) break;
        }
      }
    }
    if (!order) {
      if (Date.now() - local.created_at > 20_000 && ["submitting","unknown","accepted"].includes(local.status)) {
        this.hold("Bybit did not return the submitted order in realtime or history; no duplicate retry is allowed");
      }
      return;
    }
    const statusMap: Record<string,string> = {
      New:"open", PartiallyFilled:"partially_filled", Filled:"filled",
      Cancelled:"cancelled", PartiallyFilledCanceled:"cancelled", Deactivated:"cancelled", Rejected:"rejected"
    };
    const venueStatus = String(order.orderStatus ?? "unknown");
    const localStatus = statusMap[venueStatus] ?? "unknown";
    this.ctx.storage.sql.exec("UPDATE bot_orders SET order_id=?,status=?,filled_quantity=?,average_price=?,updated_at=?,stop_loss=?,take_profit=? WHERE client_order_id=?",
      String(order.orderId ?? local.order_id ?? ""), localStatus, String(order.cumExecQty ?? "0"),
      String(order.avgPrice ?? ""), Date.now(), String(order.stopLoss ?? local.stop_loss ?? ""), String(order.takeProfit ?? local.take_profit ?? ""), clientOrderId);
    const fills = await bybitGetAll(credentials, "/v5/execution/list", {
      category:"spot", symbol:local.symbol, orderLinkId:clientOrderId, limit:"100"
    });
    for (const fill of fills) this.persistFill(local, fill);
    const filledUnits = decimalUnits(order.cumExecQty ?? "0");
    const recordedQtyUnits = fills.reduce((sum:bigint, fill:any) => sum + decimalUnits(fill.execQty ?? "0"), 0n);
    const fillsSynced = filledUnits === 0n || recordedQtyUnits >= filledUnits;
    this.ctx.storage.sql.exec("UPDATE bot_orders SET fills_synced=? WHERE client_order_id=?", fillsSynced ? 1 : 0, clientOrderId);
    if (local.side === "Buy" && filledUnits > 0n) {
      if (decimalUnits(order.stopLoss ?? local.stop_loss ?? "0") <= 0n || decimalUnits(order.takeProfit ?? local.take_profit ?? "0") <= 0n) {
        this.hold("A filled Spot entry has no exchange-confirmed attached TP/SL bracket");
        return;
      }
      await this.ensureProtectionOrders(credentials, local, order);
    }
    this.log("order_reconciled", "Order state refreshed from Bybit Demo", {
      client_order_id:clientOrderId, venue_status:venueStatus, filled:String(order.cumExecQty ?? "0")
    });
  }
  private async assertNoForeignOrders(credentials: DemoCredentials, symbol: string): Promise<boolean> {
    const [normal, tpsl, oco] = await Promise.all([
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol,orderFilter:"Order",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol,orderFilter:"tpslOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol,orderFilter:"OcoOrder",limit:"50"})
    ]);
    const protection = [...tpsl, ...oco];
    const managedOrderIds = new Set<string>();
    for (const order of this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE symbol=? AND status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested')", symbol)) {
      managedOrderIds.add(order.client_order_id);
      if (order.order_id) managedOrderIds.add(order.order_id);
    }
    const managedProtectionIds = new Set<string>();
    for (const row of this.rows<{protection_order_ids:string}>("SELECT protection_order_ids FROM bot_orders WHERE symbol=?", symbol)) {
      try { for (const id of JSON.parse(row.protection_order_ids || "[]") as string[]) managedProtectionIds.add(id); } catch {}
    }
    const foreignNormal = normal.some((item:any) =>
      !managedOrderIds.has(String(item.orderId ?? "")) && !managedOrderIds.has(String(item.orderLinkId ?? "")));
    const foreignProtection = hasForeignProtectionOrders(protection, managedProtectionIds);
    if (foreignNormal || foreignProtection) {
      this.hold("An unrelated Spot order appeared on the managed symbol; automatic trading paused");
      return false;
    }
    return true;
  }
  private async ensureProtectionOrders(credentials: DemoCredentials, parent: BotOrderRow, venueOrder: any): Promise<void> {
    const current = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE client_order_id=?", parent.client_order_id)[0];
    let known: string[] = [];
    try { known = JSON.parse(current?.protection_order_ids || "[]") as string[]; } catch {}
    const requestedQty = decimalUnits(venueOrder.cumExecQty ?? parent.filled_quantity ?? parent.quantity);
    if (requestedQty <= 0n) return;
    if (known.length && decimalUnits(current?.protection_qty ?? "0") >= requestedQty) return;
    const [tpsl, oco] = await Promise.all([
      bybitGet(credentials, "/v5/order/realtime", {category:"spot",symbol:parent.symbol,orderFilter:"tpslOrder",limit:"50"}),
      bybitGet(credentials, "/v5/order/realtime", {category:"spot",symbol:parent.symbol,orderFilter:"OcoOrder",limit:"50"})
    ]);
    const protectionList = [...(tpsl.result?.list ?? []), ...(oco.result?.list ?? [])];
    const candidates = protectionList.filter((item:any) => {
      const created = Number(item.createdTime ?? item.updatedTime ?? 0);
      const qty = decimalUnits(item.qty ?? "0");
      return item.side === "Sell" && qty > 0n && qty === requestedQty &&
        (!created || created >= parent.created_at - 10_000);
    });
    const stopPrice = decimalUnits(parent.stop_loss ?? venueOrder.stopLoss ?? "0");
    const takePrice = decimalUnits(parent.take_profit ?? venueOrder.takeProfit ?? "0");
    const matchesDecimal = (actual: unknown, expected: bigint): boolean => {
      if (actual == null || actual === "") return false;
      try { return decimalUnits(actual) === expected; } catch { return false; }
    };
    const stopCandidates = candidates.filter((item:any) =>
      matchesDecimal(item.triggerPrice, stopPrice) || matchesDecimal(item.stopLoss, stopPrice));
    const takeCandidates = candidates.filter((item:any) =>
      matchesDecimal(item.triggerPrice, takePrice) || matchesDecimal(item.takeProfit, takePrice));
    const ids = Array.from(new Set([...stopCandidates, ...takeCandidates]
      .map((item:any) => String(item.orderId ?? "")).filter((id:string) => id.length > 0)));
    const stopQty = stopCandidates.reduce((maximum:bigint,item:any) => {
      const qty = decimalUnits(item.qty ?? "0");
      return qty > maximum ? qty : maximum;
    }, 0n);
    const takeQty = takeCandidates.reduce((maximum:bigint,item:any) => {
      const qty = decimalUnits(item.qty ?? "0");
      return qty > maximum ? qty : maximum;
    }, 0n);
    const protectedQty = stopQty < takeQty ? stopQty : takeQty;
    if (stopCandidates.length > 0 && takeCandidates.length > 0 && ids.length > 0 && ids.length <= 2 && protectedQty >= requestedQty) {
      this.ctx.storage.sql.exec("UPDATE bot_orders SET protection_order_ids=?,protection_qty=?,updated_at=? WHERE client_order_id=?",
        JSON.stringify(ids), formatUnits(protectedQty), Date.now(), parent.client_order_id);
      this.log("protection_confirmed", "Bybit Demo Spot TP/SL OCO orders confirmed", {
        client_order_id:parent.client_order_id, protection_order_ids:ids, protected_qty:formatUnits(protectedQty)
      });
    } else if (Date.now() - parent.created_at > 20_000) {
      this.hold("Bybit accepted the Spot entry but full-size attached TP/SL OCO protection could not be verified");
    }
  }
  private latestFilledBuyOrder(): BotOrderRow | undefined {
    const rows = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE side='Buy' ORDER BY created_at DESC");
    for (const row of rows) {
      try { if (decimalUnits(row.filled_quantity ?? "0") > 0n) return row; }
      catch { return row; }
    }
    return undefined;
  }
  private hasUnprotectedInventory(): boolean {
    let netQty: bigint;
    try { netQty = decimalUnits(this.accounting().net_qty); } catch { return true; }
    if (netQty <= 0n) return false;
    const latest = this.latestFilledBuyOrder();
    if (!latest) return true;
    try {
      const ids = JSON.parse(latest.protection_order_ids || "[]") as string[];
      if (!ids.length) return true;
      const protectedQty = decimalUnits(latest.protection_qty ?? "0");
      return hasProtectionShortfall(protectedQty, netQty);
    } catch { return true; }
  }
  private async reconcileProtectionOrders(credentials: DemoCredentials): Promise<void> {
    if (decimalUnits(this.accounting().net_qty) > 0n) {
      const latestEntry = this.latestFilledBuyOrder();
      if (latestEntry && (!latestEntry.protection_order_ids || latestEntry.protection_order_ids === "[]" ||
          decimalUnits(latestEntry.protection_qty ?? "0") < decimalUnits(this.accounting().net_qty))) {
        await this.ensureProtectionOrders(credentials, latestEntry, {
          cumExecQty:latestEntry.filled_quantity,
          stopLoss:latestEntry.stop_loss,
          takeProfit:latestEntry.take_profit
        });
        if (this.runtime().reconciliation_hold === 1) return;
      }
    }
    const parents = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE side='Buy' AND protection_order_ids!='[]'");
    for (const parent of parents) {
      let ids: string[] = [];
      try { ids = JSON.parse(parent.protection_order_ids || "[]") as string[]; } catch {}
      if (!ids.length) continue;
      let allTerminal = true;
      for (const id of ids) {
        const child = await bybitFindProtectionOrder(credentials, parent.symbol, id);
        if (!child) {
          this.hold("A managed Spot TP/SL child order is missing from Bybit realtime and history");
          return;
        }
        const fills = await bybitGetAll(credentials, "/v5/execution/list", {
          category:"spot", symbol:parent.symbol, orderId:id, limit:"100"
        });
        for (const fill of fills) this.persistFill(parent, fill);
        const status = String(child.orderStatus ?? "unknown");
        const terminal = ["Filled","Cancelled","Deactivated","Rejected","PartiallyFilledCanceled"].includes(status);
        if (!terminal) {
          allTerminal = false;
          const childQty = decimalUnits(child.qty ?? "0");
          const netQty = decimalUnits(this.accounting().net_qty);
          if (childQty <= 0n || childQty < netQty) {
            this.hold("A live Spot OCO leg does not cover the full bot-owned inventory");
            return;
          }
        }
      }
      if (allTerminal) {
        if (decimalUnits(this.accounting().net_qty) > 0n) {
          this.hold("Spot TP/SL OCO orders are terminal while bot-owned inventory remains; manual review required");
          return;
        }
        this.ctx.storage.sql.exec("UPDATE bot_orders SET protection_order_ids='[]',updated_at=? WHERE client_order_id=?",
          Date.now(), parent.client_order_id);
        this.log("protection_closed", "Spot TP/SL OCO completed and bot-owned inventory reconciled", {
          client_order_id:parent.client_order_id
        });
      }
    }
  }
  private persistFill(local: BotOrderRow, fill: any): void {
    const execId = String(fill.execId ?? "");
    const quantityRaw = String(fill.execQty ?? "");
    const priceRaw = String(fill.execPrice ?? "");
    const valueRaw = String(fill.execValue ?? "");
    const feeRaw = String(fill.execFee ?? "0");
    const feeCurrency = String(fill.feeCurrency ?? "");
    const side = String(fill.side ?? local.side);
    const execTime = Number(fill.execTime ?? Date.now());
    let quantity: bigint, price: bigint, value: bigint, fee: bigint;
    try {
      quantity = decimalUnits(quantityRaw);
      price = decimalUnits(priceRaw);
      value = valueRaw ? decimalUnits(valueRaw) : multiplyUnits(quantity, price);
      fee = decimalUnits(feeRaw);
    } catch {
      this.hold("Bybit returned a non-decimal execution record");
      return;
    }
    if (!execId || !Number.isSafeInteger(execTime) || execTime <= 0 ||
        quantity <= 0n || price <= 0n || value < 0n || fee < 0n ||
        (side !== "Buy" && side !== "Sell")) {
      this.hold("Bybit returned an invalid execution record");
      return;
    }
    this.ctx.storage.transactionSync(() => {
      const inserted = this.ctx.storage.sql.exec(
        "INSERT OR IGNORE INTO bot_fills (exec_id,client_order_id,order_id,symbol,side,quantity,price,value,fee,fee_currency,exec_time) VALUES (?,?,?,?,?,?,?,?,?,?,?) RETURNING exec_id",
        execId, local.client_order_id, String(fill.orderId ?? local.order_id ?? ""), local.symbol,
        side, quantityRaw, priceRaw, valueRaw || formatUnits(value), feeRaw, feeCurrency, execTime
      ).toArray();
      if (!inserted.length) return;
      const current = this.accounting();
      let netQty = decimalUnits(current.net_qty);
      let costBasis = decimalUnits(current.cost_basis);
      let realized = decimalUnits(current.realized_pnl);
      let complete = current.pnl_complete === 1;
      let fees: Record<string,string> = {};
      try { fees = JSON.parse(current.fees_json || "{}") as Record<string,string>; } catch { complete = false; }
      if (feeCurrency) fees[feeCurrency] = formatUnits(decimalUnits(fees[feeCurrency] ?? "0") + fee);
      const base = local.symbol.endsWith("USDT") ? local.symbol.slice(0,-4) : "";
      const quote = "USDT";
      if (side === "Buy") {
        netQty += quantity - (feeCurrency === base ? fee : 0n);
        costBasis += value + (feeCurrency === quote ? fee : 0n);
        if (feeCurrency && feeCurrency !== base && feeCurrency !== quote) complete = false;
      } else {
        const quantityOut = quantity + (feeCurrency === base ? fee : 0n);
        if (quantityOut > netQty) {
          this.hold("Exchange sell fill exceeds bot-owned inventory; manual reconciliation required");
          complete = false;
        } else {
          const averageCost = netQty > 0n ? costBasis * DECIMAL_SCALE / netQty : 0n;
          realized += value - (feeCurrency === quote ? fee : 0n) - multiplyUnits(averageCost, quantityOut);
          netQty -= quantityOut;
          costBasis = netQty === 0n ? 0n : costBasis - multiplyUnits(averageCost, quantityOut);
        }
        if (feeCurrency && feeCurrency !== base && feeCurrency !== quote) complete = false;
      }
      if (!feeCurrency && fee > 0n) complete = false;
      this.ctx.storage.sql.exec(
        "UPDATE bot_accounting SET net_qty=?,cost_basis=?,realized_pnl=?,fees_json=?,pnl_complete=? WHERE id=1",
        formatUnits(netQty), formatUnits(costBasis), formatUnits(realized), JSON.stringify(fees), complete ? 1 : 0
      );
      this.log("fill_recorded", "Actual Bybit Demo execution and fee recorded", {
        exec_id:execId, side, quantity:quantityRaw, price:priceRaw, fee:feeRaw, fee_currency:feeCurrency
      });
    });
  }
}



function htmlEscape(value: unknown): string {
  return String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
  })[ch]!);
}
async function telegramCall(env: Env, method: string, payload: Record<string, unknown>): Promise<any> {
  if (!env.TELEGRAM_BOT_TOKEN) throw new Error("telegram_bot_not_configured");
  const response = await fetch("https://api.telegram.org/bot" + env.TELEGRAM_BOT_TOKEN + "/" + method, {
    method:"POST", headers:{"content-type":"application/json"},
    body:JSON.stringify(payload), signal:AbortSignal.timeout(10000)
  });
  const result = await response.json() as {ok?:boolean;description?:string;result?:unknown};
  if (!response.ok || result.ok !== true) throw new Error("telegram_api_failed:" + String(result.description ?? response.status));
  return result.result;
}
async function telegramMessage(env: Env, chatId: number, text: string, replyMarkup?: Record<string, unknown>): Promise<void> {
  await telegramCall(env,"sendMessage",{
    chat_id:chatId,text,parse_mode:"HTML",disable_web_page_preview:true,
    ...(replyMarkup ? {reply_markup:replyMarkup} : {})
  });
}
type TelegramButton = {text:string;callback_data:string};
function telegramKeyboard(rows: TelegramButton[][]): Record<string, unknown> { return {inline_keyboard:rows}; }
function telegramMainMenu(): Record<string, unknown> {
  return telegramKeyboard([
    [{text:"🎯 Стратегия",callback_data:"menu:strategy"},{text:"🏦 Биржа",callback_data:"menu:exchange"}],
    [{text:"📊 Позиции и ордера",callback_data:"menu:portfolio"}],
    [{text:"🎛 Управление",callback_data:"menu:control"},{text:"📈 Отчёты",callback_data:"menu:reports"}],
    [{text:"⚙️ Система",callback_data:"menu:system"}]
  ]);
}
function telegramSubmenu(section: string): {text:string;keyboard:Record<string,unknown>} | null {
  const menus:Record<string,{title:string;rows:TelegramButton[][]}> = {
    strategy:{title:"🎯 <b>СТРАТЕГИЯ</b>\nВыбери рынок или стиль. Недоступные режимы пока не активируются.",rows:[
      [{text:"Спот · доступен",callback_data:"strategy:spot"},{text:"Фьючерсы · скоро",callback_data:"strategy:futures"}],
      [{text:"Скальпинг",callback_data:"strategy:scalping"},{text:"Интрадей",callback_data:"strategy:intraday"}],
      [{text:"Свинг",callback_data:"strategy:swing"},{text:"Таймфрейм",callback_data:"strategy:timeframe"}],
      [{text:"💰 Сумма сделки",callback_data:"settings:budget"},{text:"🪙 Торговая пара",callback_data:"settings:pair"}],
      [{text:"Плечо",callback_data:"strategy:leverage"},{text:"Параметры",callback_data:"cmd:settings"}],
      [{text:"⬅️ Главное меню",callback_data:"menu:home"}]
    ]},
    exchange:{title:"🏦 <b>БИРЖА И АККАУНТ</b>",rows:[
      [{text:"Подключить Bybit Demo",callback_data:"cmd:connect"}],
      [{text:"Баланс",callback_data:"cmd:balance"},{text:"Отключить",callback_data:"cmd:disconnect"}],
      [{text:"⬅️ Главное меню",callback_data:"menu:home"}]
    ]},
    portfolio:{title:"📊 <b>ПОЗИЦИИ И ОРДЕРА</b>",rows:[
      [{text:"Позиции",callback_data:"cmd:positions"},{text:"Ордера",callback_data:"cmd:orders"}],
      [{text:"Сделки",callback_data:"cmd:trades"}],[{text:"⬅️ Главное меню",callback_data:"menu:home"}]
    ]},
    control:{title:"🎛 <b>УПРАВЛЕНИЕ БОТОМ</b>",rows:[
      [{text:"▶️ Запустить Demo",callback_data:"cmd:startbot"}],
      [{text:"⏸ Пауза",callback_data:"cmd:pause"},{text:"⏹ Остановить",callback_data:"cmd:stop"}],
      [{text:"🆘 Аварийная остановка",callback_data:"cmd:kill"}],[{text:"⬅️ Главное меню",callback_data:"menu:home"}]
    ]},
    reports:{title:"📈 <b>ОТЧЁТЫ</b>",rows:[
      [{text:"P&L",callback_data:"cmd:pnl"},{text:"Полный отчёт",callback_data:"cmd:report"}],
      [{text:"Журнал",callback_data:"cmd:journal"}],[{text:"⬅️ Главное меню",callback_data:"menu:home"}]
    ]},
    system:{title:"⚙️ <b>СИСТЕМА И БЕЗОПАСНОСТЬ</b>",rows:[
      [{text:"Статус",callback_data:"cmd:status"},{text:"Активность",callback_data:"cmd:activity"}],
      [{text:"Python Engine",callback_data:"cmd:engine"},{text:"Риск-контроль",callback_data:"cmd:risk"}],
      [{text:"Сверка с биржей",callback_data:"cmd:reconcile"}],[{text:"⬅️ Главное меню",callback_data:"menu:home"}]
    ]}
  };
  const item=menus[section]; return item ? {text:item.title,keyboard:telegramKeyboard(item.rows)} : null;
}
async function telegramAccount(env: Env): Promise<any> {
  const response = await handleDemoAccount(env);
  const data = await response.json() as any;
  if (!response.ok || data.connected !== true) throw new Error(data.reason ?? data.error ?? "Bybit Demo is not connected");
  return data;
}
function telegramMoney(value: unknown, digits = 4): string {
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:digits}) : "—";
}
async function syncTelegramMenu(env: Env, chatId: number): Promise<Record<string, unknown>> {
      const commands = [
        {command:"start",description:"Главное меню"},
        {command:"help",description:"Помощь"},
        {command:"strategy",description:"Стратегия и рынок"},
        {command:"exchange",description:"Биржа и аккаунт"},
        {command:"portfolio",description:"Позиции и ордера"},
        {command:"control",description:"Управление ботом"},
        {command:"reports",description:"Финансовые отчёты"},
        {command:"system",description:"Состояние и безопасность"}
      ];
  await telegramCall(env,"deleteMyCommands",{});
  await telegramCall(env,"deleteMyCommands",{scope:{type:"chat",chat_id:chatId}});
  await telegramCall(env,"setMyCommands",{commands});
  await telegramCall(env,"setMyCommands",{commands,scope:{type:"chat",chat_id:chatId}});
  await telegramCall(env,"setChatMenuButton",{menu_button:{type:"commands"}});
  await telegramCall(env,"setChatMenuButton",{chat_id:chatId,menu_button:{type:"commands"}});
  const [globalCommands,chatCommands,globalMenu,chatMenu] = await Promise.all([
    telegramCall(env,"getMyCommands",{}),
    telegramCall(env,"getMyCommands",{scope:{type:"chat",chat_id:chatId}}),
    telegramCall(env,"getChatMenuButton",{}),
    telegramCall(env,"getChatMenuButton",{chat_id:chatId})
  ]);
  const result = {
    commandCount: commands.length,
    globalCommandCount: Array.isArray(globalCommands) ? globalCommands.length : -1,
    chatCommandCount: Array.isArray(chatCommands) ? chatCommands.length : -1,
    globalMenuType: globalMenu?.type ?? "unknown",
    chatMenuType: chatMenu?.type ?? "unknown"
  };
  if (result.globalCommandCount !== commands.length ||
      result.chatCommandCount !== commands.length ||
      result.globalMenuType !== "commands" ||
      result.chatMenuType !== "commands") {
    throw new Error("telegram_menu_verification_failed:" + JSON.stringify(result));
  }
  return result;
}

const TELEGRAM_WEBHOOK_URL = "https://autonomous-trading-bot-private-pwa.fernjs44.workers.dev/telegram/webhook";

async function ensureTelegramWebhook(env: Env): Promise<{configured:boolean;changed:boolean}|null> {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_WEBHOOK_SECRET) return null;
  const before = await telegramCall(env,"getWebhookInfo",{});
  const beforeUrl = typeof before?.url === "string" ? before.url : "";
  const changed = beforeUrl !== TELEGRAM_WEBHOOK_URL;
  // setWebhook also updates allowed_updates when the URL itself is unchanged.
  await telegramCall(env,"setWebhook",{
    url:TELEGRAM_WEBHOOK_URL,
    secret_token:env.TELEGRAM_WEBHOOK_SECRET,
    allowed_updates:["message","callback_query"],
    drop_pending_updates:false
  });
  const verified = await telegramCall(env,"getWebhookInfo",{});
  if (verified?.url !== TELEGRAM_WEBHOOK_URL) {
    throw new Error("telegram_webhook_target_verification_failed");
  }
  return {configured:true,changed};
}

async function claimTelegramUpdate(env: Env, updateId: number): Promise<boolean> {
  const row = await env.AUTH_DB.prepare(
    "INSERT OR IGNORE INTO telegram_updates(update_id,processed_at) VALUES(?1,?2) RETURNING update_id"
  ).bind(String(updateId),new Date().toISOString()).first<{update_id:string}>();
  return row !== null;
}

async function handleTelegramWebhook(req: Request, url: URL, env: Env): Promise<Response> {
  const secret = env.TELEGRAM_WEBHOOK_SECRET ?? "";
  if (!secret || !env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_ALLOWED_USER_ID) {
    return json({error:"telegram_not_configured"},503);
  }
  const supplied = req.headers.get("X-Telegram-Bot-Api-Secret-Token") ?? "";
  if (!equal(enc.encode(secret),enc.encode(supplied))) return json({error:"unauthorized"},401);
  if (req.method !== "POST") return json({error:"method_not_allowed"},405,{Allow:"POST"});
  const raw = await readLimited(req,16384);
  if (raw === null) return json({error:"request_too_large"},413);
  let update: any;
  try { update = JSON.parse(raw || "{}"); } catch { return json({error:"invalid_json"},400); }
  const updateId = update?.update_id;
  if (!Number.isSafeInteger(updateId) || updateId < 0) return json({error:"invalid_update_id"},400);
  const callback = update?.callback_query;
  const message = update?.message ?? callback?.message;
  const sender = update?.message ? message : (callback && message ? {from:callback.from,chat:message.chat} : null);
  const callbackData = typeof callback?.data === "string" ? callback.data : "";
  if (!isTelegramOwnerPrivateMessage(sender,env.TELEGRAM_ALLOWED_USER_ID) ||
      (!callback && typeof message?.text !== "string") || (callback && !callbackData)) {
    // Unknown users and group messages receive no response and no account information.
    return json({ok:true});
  }
  const chatId = Number(message.chat?.id);
  if (!Number.isSafeInteger(chatId) || chatId <= 0) return json({ok:true});
  try {
    if (!(await claimTelegramUpdate(env,updateId))) return json({ok:true});
  } catch {
    return json({error:"telegram_storage_unavailable"},503);
  }
  if (callback) {
    await telegramCall(env,"answerCallbackQuery",{callback_query_id:callback.id});
    if (callbackData === "menu:home") {
      await telegramMessage(env,chatId,"<b>◈ TRADING CONTROL</b>\nВыбери раздел:",telegramMainMenu());
      return json({ok:true});
    }
    if (callbackData.startsWith("menu:")) {
      const submenu=telegramSubmenu(callbackData.slice(5));
      if (submenu) await telegramMessage(env,chatId,submenu.text,submenu.keyboard);
      return json({ok:true});
    }
    if (callbackData === "settings:budget") {
      const settingsController = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
      const state = await settingsController.status();
      await telegramMessage(env,chatId,
        "💰 <b>СУММА НА ОДНУ СДЕЛКУ</b>\nТекущий лимит: <b>" + htmlEscape(state.order_notional_usdt) +
        " USDT</b>\nВыбери сумму. Это бюджет одной сделки, а не весь баланс аккаунта.",
        telegramKeyboard([
          [{text:"5 USDT",callback_data:"budget:5"},{text:"10 USDT",callback_data:"budget:10"}],
          [{text:"15 USDT",callback_data:"budget:15"},{text:"20 USDT",callback_data:"budget:20"}],
          [{text:"25 USDT · максимум",callback_data:"budget:25"}],
          [{text:"⬅️ Назад",callback_data:"menu:strategy"}]
        ]));
      return json({ok:true});
    }
    if (callbackData.startsWith("budget:")) {
      const amount = callbackData.slice(7);
      if (!["5","10","15","20","25"].includes(amount)) {
        await telegramMessage(env,chatId,"Неизвестный размер сделки.");
        return json({ok:true});
      }
      const settingsController = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
      const state = await settingsController.configure({order_notional_usdt:amount});
      await telegramMessage(env,chatId,
        "✅ <b>Сумма сделки сохранена</b>\nБюджет на один вход: <b>" +
        htmlEscape(state.order_notional_usdt) + " USDT</b>\nНастройка применяется при следующем запуске.");
      return json({ok:true});
    }
    if (callbackData === "settings:pair") {
      const settingsController = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
      const state = await settingsController.status();
      await telegramMessage(env,chatId,
        "🪙 <b>ТОРГОВАЯ ПАРА</b>\nТекущая пара: <b>" + htmlEscape(state.symbol) +
        "</b>\nВыбери USDT-рынок Bybit Demo. Пара будет проверена на бирже.",
        telegramKeyboard([
          [{text:"BTCUSDT",callback_data:"pair:BTCUSDT"},{text:"ETHUSDT",callback_data:"pair:ETHUSDT"}],
          [{text:"SOLUSDT",callback_data:"pair:SOLUSDT"},{text:"XRPUSDT",callback_data:"pair:XRPUSDT"}],
          [{text:"DOGEUSDT",callback_data:"pair:DOGEUSDT"}],
          [{text:"⬅️ Назад",callback_data:"menu:strategy"}]
        ]));
      return json({ok:true});
    }
    if (callbackData.startsWith("pair:")) {
      const symbol = callbackData.slice(5);
      if (!["BTCUSDT","ETHUSDT","SOLUSDT","XRPUSDT","DOGEUSDT"].includes(symbol)) {
        await telegramMessage(env,chatId,"Неизвестная торговая пара.");
        return json({ok:true});
      }
      const settingsController = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
      const state = await settingsController.configure({symbol});
      await telegramMessage(env,chatId,
        "✅ <b>Торговая пара сохранена</b>\nПара: <b>" + htmlEscape(state.symbol) +
        "</b>\nНастройка применяется при следующем запуске.");
      return json({ok:true});
    }
    if (callbackData.startsWith("strategy:")) {
      const option=callbackData.slice(9);
      const messages:Record<string,string> = {
        spot:"🟢 <b>Спот</b> — текущий реализованный режим Bybit Demo Spot.",
        futures:"⛔ Фьючерсы пока не реализованы. Настройка не изменена.",
        scalping:"⛔ Отдельная стратегия скальпинга пока не реализована. Настройка не изменена.",
        intraday:"⛔ Отдельная интрадей-стратегия пока не реализована. Настройка не изменена.",
        swing:"⛔ Свинг-стратегия пока не реализована. Настройка не изменена.",
        timeframe:"⛔ Выбор таймфрейма пока не подключён к исполняемому движку. Настройка не изменена.",
        leverage:"⛔ Плечо недоступно в текущем Spot-режиме. Настройка не изменена."
      };
      await telegramMessage(env,chatId,messages[option] ?? "Неизвестная настройка.");
      return json({ok:true});
    }
  }
  const rawText = callbackData.startsWith("cmd:") ? "/" + callbackData.slice(4) : (message.text ?? "");
  const parts = rawText.trim().split(/\s+/);
  const command = (parts.shift() ?? "").split("@")[0].toLowerCase();
  const controller = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
  try {
    let reply = "";
    if (command === "/start" || command === "/help") {
      // Do not rely on the next cron tick: Telegram must deliver callback_query
      // updates before any inline keyboard buttons can work.
      const webhook = await ensureTelegramWebhook(env);
      if (!webhook?.configured) throw new Error("telegram_webhook_not_configured");
      await syncTelegramMenu(env,chatId);
      reply = "<b>◈ TRADING CONTROL</b>\n<i>Личный терминал управления</i>\n\n" +
        "🟢 Доступ: только владелец\n🧪 Режим: Bybit Demo\n\n" +
        "Выбери раздел в меню ниже. Все прежние функции сохранены внутри разделов.\n\n" +
        "<i>Сейчас доступен Bybit Demo Spot · SMA(5/20). Live-торговля не включена.</i>";
    } else if (["/menu","/strategy","/exchange","/portfolio","/control","/reports","/system"].includes(command)) {
      const section=command === "/menu" ? "home" : command.slice(1);
      const submenu=section === "home" ? null : telegramSubmenu(section);
      await telegramMessage(env,chatId,section === "home" ? "<b>◈ TRADING CONTROL</b>\nВыбери раздел:" : (submenu?.text ?? "Раздел не найден."),section === "home" ? telegramMainMenu() : submenu?.keyboard);
      return json({ok:true});
    } else if (command === "/connect") {
      reply = "<b>🔐 Подключение Bybit Demo</b>\n\n" +
        "Открой защищённую страницу подключения, войди в личную панель и добавь Demo API Key и Secret:\n" +
        "<a href=\"" + htmlEscape(url.origin + "/") + "\">Открыть защищённую страницу</a>\n\n" +
        "⚠️ Не отправляй API-ключи сообщением в Telegram. Нужен отдельный ключ Bybit Demo с минимальными разрешениями.";
    } else if (command === "/status" || command === "/activity") {
      const [state, credentials] = await Promise.all([controller.status(),loadStoredDemo(env)]);
      const lastTick = Number(state.last_tick_at ?? 0);
      const age = lastTick > 0 ? Math.max(0,Math.floor((Date.now()-lastTick)/1000)) : null;
      const active = state.running === true && age !== null && age < 180;
      reply = "<b>◈ СОСТОЯНИЕ СИСТЕМЫ</b>\n\n" +
        (active ? "🟢" : state.running ? "🟠" : "⚪") + " Бот: <b>" + htmlEscape(state.status ?? "unknown") + "</b>\n" +
        "Биржа: <b>" + (credentials ? "Bybit Demo подключена" : "не подключена") + "</b>\n" +
        "Стратегия: <b>SMA(5/20)</b>\n" +
        "Инструмент: <b>" + htmlEscape(state.symbol ?? "—") + "</b>\n" +
        "Бюджет на вход: <b>" + htmlEscape(state.order_notional_usdt ?? "—") + " USDT</b>\n" +
        "Последний цикл: <b>" + (age === null ? "ещё не выполнялся" : age + " сек. назад") + "</b>\n" +
        "Контроль безопасности: <b>" + (state.reconciliation_hold ? "⛔ HOLD" : "🟢 OK") + "</b>" +
        (state.last_error ? "\n\n⚠️ " + htmlEscape(state.last_error) : "");
      if (command === "/activity") {
        const journal:any = await controller.journal(5);
        const events = journal.events ?? [];
        reply += "\n\n<b>ПОСЛЕДНИЕ СОБЫТИЯ</b>\n" + (events.length ?
          events.slice(0,5).map((e:any)=>"• <b>"+htmlEscape(e.event_type)+"</b> — "+htmlEscape(e.message)).join("\n") :
          "Новых событий нет.");
      }
    } else if (command === "/startbot") {
      const config: Record<string,unknown> = {};
      if (parts[0]) config.symbol = parts[0].toUpperCase();
      if (parts[1]) config.order_notional_usdt = parts[1];
      const state = await controller.start(config);
      reply = "🟢 <b>Demo-стратегия запущена</b>\n\n" +
        "Инструмент: <b>" + htmlEscape(state.symbol) + "</b>\n" +
        "Бюджет на вход: <b>" + htmlEscape(state.order_notional_usdt) + " USDT</b>\n" +
        "Алгоритм: <b>SMA(5/20)</b>\n\n" +
        "Запуск принят контроллером. Фактические сделки и состояние смотри через /status.";
    } else if (command === "/stop" || command === "/pause" || command === "/kill") {
      const state = await controller.stop();
      const heading = command === "/kill" ? "⛔ <b>АВАРИЙНАЯ ОСТАНОВКА</b>" :
        command === "/pause" ? "⏸ <b>ТОРГОВЛЯ ПРИОСТАНОВЛЕНА</b>" : "🛑 <b>БОТ ОСТАНОВЛЕН</b>";
      reply = heading + "\n\nНовые входы отключены. Открытые обычные ордера отменяются и сверяются; защитные TP/SL-ордера по существующей позиции могут оставаться активными.\n\n" +
        "Состояние: <b>" + htmlEscape(state.status) + "</b>" +
        (state.reconciliation_hold ? "\n⚠️ Требуется сверка: /reconcile" : "");
    } else if (command === "/balance") {
      const account = await telegramAccount(env);
      const a = account.account ?? {};
      const coins = (a.coins ?? []).filter((c:any)=>Number(c.walletBalance)>0).slice(0,12);
      reply = "<b>◈ БАЛАНС BYBIT DEMO</b>\n\n" +
        "💰 Equity: <b>" + telegramMoney(a.totalEquity) + " USDT</b>\n" +
        "Кошелёк: <b>" + telegramMoney(a.totalWalletBalance) + " USDT</b>\n\n" +
        (coins.length ? coins.map((c:any)=>"• "+htmlEscape(c.coin)+": <b>"+telegramMoney(c.walletBalance,8)+"</b>").join("\n") : "Нет ненулевых остатков.");
    } else if (command === "/positions") {
      const [account,state] = await Promise.all([telegramAccount(env),controller.status()]);
      const positions = account.positions ?? [];
      const items = positions
        .filter((p:any) => Number(p.size ?? 0) > 0)
        .map((p:any) => "• <b>" + htmlEscape(p.symbol) + "</b> " + htmlEscape(p.side) +
          "\n  Объём: " + htmlEscape(p.size) +
          "\n  Нереализованный P&amp;L: <b>" + telegramMoney(p.unrealisedPnl) + " USDT</b>");
      const trading:any = state.trading ?? {};
      const botQty = Number(trading.position_qty ?? 0);
      if (botQty > 0) items.unshift("• <b>"+htmlEscape(state.symbol)+"</b> Spot · позиция бота\n  Объём: "+htmlEscape(trading.position_qty)+"\n  Нереализованный P&amp;L: <b>"+telegramMoney(trading.unrealized_pnl_quote)+" USDT</b>");
      reply = "<b>◈ ПОЗИЦИИ</b>\n\n" + (items.length ? items.join("\n\n") : "Открытых позиций нет.");
    } else if (command === "/orders") {
      const account = await telegramAccount(env);
      const orders = account.openOrders ?? [];
      reply = "<b>◈ ОТКРЫТЫЕ ОРДЕРА</b>\n\n" + (orders.length ?
        orders.slice(0,20).map((o:any)=>"• <b>"+htmlEscape(o.symbol)+"</b> "+htmlEscape(o.side)+" "+htmlEscape(o.orderType)+"\n  "+htmlEscape(o.qty)+" @ "+htmlEscape(o.price)+" · "+htmlEscape(o.orderStatus)).join("\n\n") :
        "Открытых ордеров нет.");
    } else if (command === "/pnl") {
      const state = await controller.status();
      const t:any = state.trading ?? {};
      const realized = Number(t.realized_pnl_quote ?? 0);
      const unrealized = Number(t.unrealized_pnl_quote ?? 0);
      const total = Number(t.total_pnl_quote ?? 0);
      reply = "<b>◈ РЕЗУЛЬТАТ БОТА</b>\n\n" +
        "🟢 Реализовано: <b>" + telegramMoney(realized) + " USDT</b>\n" +
        "📊 Нереализовано: <b>" + telegramMoney(unrealized) + " USDT</b>\n" +
        (total >= 0 ? "📈" : "📉") + " Итого: <b>" + telegramMoney(total) + " USDT</b>\n" +
        "Учёт комиссий: <b>" + (t.pnl_complete ? "полный" : "неполный") + "</b>\n\n" +
        "<i>Это P&amp;L, учтённый для позиции самого бота, а не доходность всего биржевого аккаунта.</i>";
    } else if (command === "/engine") {
      const health = await env.PYTHON_ENGINE.health();
      reply = "<b>◈ PYTHON ENGINE</b>\n\n" +
        "Статус: <b>" + (health.ready === true ? "🟢 READY" : "🔴 UNAVAILABLE") + "</b>\n" +
        "Движок: <b>" + htmlEscape(health.engine ?? "—") + "</b>\n" +
        "Стратегия: <b>" + htmlEscape(health.strategy ?? "—") + "</b>\n" +
        "Режим: <b>Demo only</b>";
    } else if (command === "/risk") {
      const state:any = await controller.status();
      const trading:any = state.trading ?? {};
      reply = "<b>◈ RISK &amp; SAFETY REPORT</b>\n\n" +
        "Контроль безопасности: <b>" + (state.reconciliation_hold ? "⛔ HOLD" : "🟢 CLEAR") + "</b>\n" +
        "Статус бота: <b>" + htmlEscape(state.status ?? "unknown") + "</b>\n" +
        "Инструмент: <b>" + htmlEscape(state.symbol ?? "—") + "</b>\n" +
        "Размер входа: <b>" + htmlEscape(state.order_notional_usdt ?? "—") + " USDT</b>\n" +
        "Позиция бота: <b>" + htmlEscape(trading.position_qty ?? "0") + "</b>\n" +
        "Учёт P&amp;L: <b>" + (trading.pnl_complete ? "полный" : "неполный") + "</b>" +
        (state.last_error ? "\n\n⚠️ <b>Последняя ошибка:</b> " + htmlEscape(state.last_error) : "");
    } else if (command === "/report") {
      const [state,journal,engine] = await Promise.all([
        controller.status(), controller.journal(50), env.PYTHON_ENGINE.health()
      ]);
      let account:any = null;
      try { account = await telegramAccount(env); } catch {}
      const trading:any = state.trading ?? {};
      const acct:any = account?.account ?? {};
      const fills = Array.isArray(journal.fills) ? journal.fills : [];
      const orders = Array.isArray(account?.openOrders) ? account.openOrders : [];
      const positions = Array.isArray(account?.positions) ? account.positions.filter((p:any)=>Number(p.size ?? 0)>0) : [];
      const positionLines = positions.slice(0,4).map((p:any)=>"• "+htmlEscape(p.symbol)+" "+htmlEscape(p.side)+" · "+htmlEscape(p.size)+" · P&amp;L "+telegramMoney(p.unrealisedPnl)+" USDT").join("\n") || "Нет открытых позиций.";
      const orderLines = orders.slice(0,4).map((o:any)=>"• "+htmlEscape(o.symbol)+" "+htmlEscape(o.side)+" "+htmlEscape(o.orderType)+" · "+htmlEscape(o.orderStatus)).join("\n") || "Нет открытых ордеров.";
      const age = Number(state.last_tick_at ?? 0) > 0 ? Math.max(0,Math.floor((Date.now()-Number(state.last_tick_at))/1000)) + " сек. назад" : "нет данных";
      const total = Number(trading.total_pnl_quote ?? 0);
      reply = "<b>╔══ ПОЛНЫЙ ОТЧЁТ БОТА ══╗</b>\n" +
        (state.running ? "🟢" : "⚪") + " Состояние: <b>" + htmlEscape(state.status ?? "unknown") + "</b>\n" +
        "Биржа: <b>" + (account ? "Bybit Demo" : "не подключена / недоступна") + "</b>\n" +
        "Python engine: <b>" + (engine.ready === true ? "READY" : "UNAVAILABLE") + "</b>\n\n" +
        "<b>СТРАТЕГИЯ</b>\n" +
        "Алгоритм: SMA(5/20) · Spot\n" +
        "Пара: <b>" + htmlEscape(state.symbol ?? "—") + "</b>\n" +
        "Размер входа: <b>" + htmlEscape(state.order_notional_usdt ?? "—") + " USDT</b>\n" +
        "Последний цикл: <b>" + age + "</b>\n\n" +
        "<b>ФИНАНСЫ БОТА</b>\n" +
        "Реализованный P&amp;L: <b>" + telegramMoney(trading.realized_pnl_quote) + " USDT</b>\n" +
        "Нереализованный P&amp;L: <b>" + telegramMoney(trading.unrealized_pnl_quote) + " USDT</b>\n" +
        (total >= 0 ? "📈" : "📉") + " Общий P&amp;L: <b>" + telegramMoney(total) + " USDT</b>\n" +
        "Комиссии учтены: <b>" + (trading.pnl_complete ? "да" : "не полностью") + "</b>\n" +
        "Комиссии по валютам: <b>" + htmlEscape(Object.entries(trading.fees_by_currency ?? {}).map(([currency,value])=>currency+" "+String(value)).join(", ") || "нет данных") + "</b>\n" +
        "Позиция бота: <b>" + htmlEscape(trading.position_qty ?? "0") + "</b>\n\n" +
        "<b>БИРЖЕВОЙ АККАУНТ</b>\n" +
        "Equity: <b>" + (account ? telegramMoney(acct.totalEquity) + " USDT" : "—") + "</b>\n" +
        "Баланс кошелька: <b>" + (account ? telegramMoney(acct.totalWalletBalance) + " USDT" : "—") + "</b>\n" +
        "Открытых позиций: <b>" + positions.length + "</b>\n" + positionLines + "\n" +
        "Открытых ордеров: <b>" + orders.length + "</b>\n" + orderLines + "\n\n" +
        "<b>КОНТРОЛЬ</b>\n" +
        "Reconciliation: <b>" + (state.reconciliation_hold ? "⛔ HOLD" : "🟢 CLEAR") + "</b>\n" +
        "Записей исполнений в журнале: <b>" + fills.length + "</b>\n" +
        "Последний цикл: <b>" + age + "</b>" +
        (state.last_error ? "\n\n⚠️ <b>Последняя ошибка:</b> " + htmlEscape(state.last_error) : "") +
        "\n\n<i>Отчёт собран из текущего состояния контроллера и Bybit Demo. Исторический P&amp;L всего аккаунта не подменяется данными бота.</i>";
    } else if (command === "/trades") {
      const journal:any = await controller.journal(12);
      const fills = journal.fills ?? [];
      reply = "<b>◈ ПОСЛЕДНИЕ ИСПОЛНЕНИЯ</b>\n\n" + (fills.length ?
        fills.slice(0,12).map((f:any)=>"• <b>"+htmlEscape(f.symbol ?? "—")+"</b> "+htmlEscape(f.side ?? "—")+
          "\n  Количество: "+htmlEscape(f.quantity ?? f.exec_qty ?? "—")+
          "\n  Цена: "+htmlEscape(f.price ?? f.exec_price ?? "—")+
          "\n  Время: "+htmlEscape(f.exec_time ?? f.created_at ?? "—")).join("\n\n") :
        "Исполнений в журнале пока нет.");
    } else if (command === "/reconcile") {
      const state = await controller.reconcile();
      reply = "🔄 <b>Сверка завершена</b>\n\nСтатус: <b>" + htmlEscape(state.status) + "</b>\n" +
        (state.reconciliation_hold ? "⛔ Торговля остаётся заблокированной до устранения расхождений." : "🟢 Сверка пройдена. Бот остаётся остановленным.");
    } else if (command === "/journal") {
      const journal:any = await controller.journal(8);
      const events = journal.events ?? [];
      reply = "<b>◈ ПОСЛЕДНИЕ СОБЫТИЯ</b>\n\n" + (events.length ?
        events.map((e:any)=>"• <b>"+htmlEscape(e.event_type)+"</b>\n"+htmlEscape(e.message)+"\n"+new Date(Number(e.created_at)).toLocaleString("ru-RU")).join("\n\n") :
        "Событий пока нет.");
    } else if (command === "/disconnect") {
      const key = await ownerKey(env);
      await controller.removeDemoCredentials(key);
      reply = "🔌 <b>Bybit Demo отключена</b>\n\nКлючи удалены из хранилища. Отключение невозможно, пока бот активен, есть позиция или незавершённые защитные ордера.";
    } else if (command === "/settings") {
      const state = await controller.status();
      reply = "<b>◈ НАСТРОЙКИ</b>\n\nБиржа: Bybit Demo\nРынок: Spot\nСтратегия: SMA(5/20)\nПара: <b>"+htmlEscape(state.symbol)+"</b>\nБюджет на вход: <b>"+htmlEscape(state.order_notional_usdt)+" USDT</b>\nЛимит бюджета на вход: 5–25 USDT\nРежим: Demo only";
    } else {
      reply = "Неизвестная команда. Напиши /help — покажу список доступных команд.";
    }
    await telegramMessage(env,chatId,reply,command === "/start" || command === "/help" ? telegramMainMenu() : undefined);
  } catch (error) {
    const reason = error instanceof Error ? error.message : "command_failed";
    await telegramMessage(env,chatId,"⚠️ <b>Команда не выполнена</b>\n\n"+htmlEscape(reason));
  }
  return json({ok:true});
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url), path = url.pathname;
    if (path === "/telegram/webhook") return handleTelegramWebhook(req,url,env);
    if (path.startsWith("/api/bot/")) {
      const secret = env.APP_ACCESS_PASSWORD;
      if (!secret || secret.length < 16 || !env.AUTH_DB) return secure(json({error:"authentication_not_configured"},503));
      if (!(await validSession(req,secret))) return secure(json({error:"unauthorized"},401));
      const controller = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
      if (path === "/api/bot/status") {
        if (req.method !== "GET") return secure(json({error:"method_not_allowed"},405,{Allow:"GET"}));
        return secure(json(await controller.status()));
      }
      if (path === "/api/bot/journal") {
        if (req.method !== "GET") return secure(json({error:"method_not_allowed"},405,{Allow:"GET"}));
        return secure(json(await controller.journal(Number(url.searchParams.get("limit") ?? "50"))));
      }
      if (path === "/api/bot/start") {
        if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
        if (req.headers.get("Origin") !== url.origin) return secure(json({error:"origin_not_allowed"},403));
        let body: Record<string,unknown> = {};
        try {
          const raw = await readLimited(req,4096);
          if (raw === null) return secure(json({error:"request_too_large"},413));
          body = raw ? JSON.parse(raw) as Record<string,unknown> : {};
        } catch { return secure(json({error:"invalid_request"},400)); }
        try { return secure(json(await controller.start(body))); }
        catch (error) { return secure(json({error:error instanceof Error ? error.message : "bot_start_failed"},409)); }
      }
      if (path === "/api/bot/test-order") {
        if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
        if (req.headers.get("Origin") !== url.origin) return secure(json({error:"origin_not_allowed"},403));
        try { return secure(json(await controller.requestTestOrder())); }
        catch (error) { return secure(json({error:error instanceof Error ? error.message : "demo_test_order_failed"},409)); }
      }
      if (path === "/api/bot/reconcile") {
        if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
        if (req.headers.get("Origin") !== url.origin) return secure(json({error:"origin_not_allowed"},403));
        try { return secure(json(await controller.reconcile())); }
        catch (error) { return secure(json({error:error instanceof Error ? error.message : "reconciliation_failed"},409)); }
      }
      if (path === "/api/bot/stop") {
        if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
        if (req.headers.get("Origin") !== url.origin) return secure(json({error:"origin_not_allowed"},403));
        try { return secure(json(await controller.stop())); }
        catch (error) { return secure(json({error:error instanceof Error ? error.message : "bot_stop_failed"},502)); }
      }
      const cancelMatch = path.match(/^\/api\/bot\/orders\/([A-Za-z0-9_-]{1,36})\/cancel$/);
      if (cancelMatch) {
        if (req.method !== "POST") return secure(json({error:"method_not_allowed"},405,{Allow:"POST"}));
        if (req.headers.get("Origin") !== url.origin) return secure(json({error:"origin_not_allowed"},403));
        try { return secure(json(await controller.cancelOrder(cancelMatch[1]))); }
        catch (error) { return secure(json({error:error instanceof Error ? error.message : "order_cancel_failed"},409)); }
      }
      return secure(json({error:"not_found"},404));
    }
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
        try {
          const key = await ownerKey(env);
          const controller = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(key));
          await controller.removeDemoCredentials(key);
          return secure(json({connected:false}));
        } catch (error) {
          return secure(json({error:error instanceof Error ? error.message : "demo_disconnect_blocked"},409));
        }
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
        let bot: Record<string,unknown> = {};
        try { demoConnected = Boolean(await env.AUTH_DB.prepare("SELECT owner_key FROM demo_exchange_credentials WHERE owner_key=?1").bind(await ownerKey(env)).first()); } catch {}
        try { engine = await env.PYTHON_ENGINE.health(); } catch {}
        try {
          const controller = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
          bot = await controller.status();
        } catch {}
        const engineReady = engine.ready === true;
        const running = bot.running === true;
        return secure(json({status:"gateway_online",trading_engine:engineReady ? "connected" : "unavailable",engine_version:engine.engine ?? null,strategy:engine.strategy ?? null,demo_exchange:demoConnected ? "connected" : "not_connected",demo_trading:demoConnected,execution:running ? "running" : "stopped",bot_status:bot.status ?? "stopped",bot_last_error:bot.last_error ?? null,reconciliation_hold:bot.reconciliation_hold === true}));
      }
      return secure(json({error:"not_found"},404));
    }
    if (req.method !== "GET" && req.method !== "HEAD") return secure(json({error:"method_not_allowed"},405));
    return secure(await env.ASSETS.fetch(req));
  },
  async scheduled(_event: unknown, env: Env): Promise<void> {
    try {
      const webhook = await ensureTelegramWebhook(env);
      if (webhook) console.log("telegram_webhook_verified",JSON.stringify(webhook));
      else console.warn("telegram_webhook_registration_skipped: required secrets are missing");
    } catch (error) {
      console.error("telegram_webhook_registration_failed",error instanceof Error ? error.message : "unknown_error");
    }
    const chatId = Number(env.TELEGRAM_ALLOWED_USER_ID ?? "");
    if (!Number.isSafeInteger(chatId) || chatId <= 0) {
      console.error("telegram_menu_sync_skipped: invalid owner chat configuration");
      return;
    }
    try {
      const result = await syncTelegramMenu(env,chatId);
      console.log("telegram_menu_sync_verified",JSON.stringify(result));
    } catch (error) {
      console.error("telegram_menu_sync_failed",error instanceof Error ? error.message : "unknown_error");
    }
  }
};