import { DurableObject } from "cloudflare:workers";
import { isRunCurrent, canBeginStart, canChangeSymbol, withinNotionalCap, protectionCoversQuantity, hasForeignOpenOrders } from "./execution-guards.mjs";

interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  AUTH_DB: { prepare(sql: string): { bind(...values: unknown[]): { first<T>(): Promise<T | null>; run(): Promise<unknown> } } };
  APP_ACCESS_PASSWORD?: string;
  OWNER_EMAIL?: string;
  DEMO_CREDENTIALS_ENCRYPTION_KEY?: string;
  PYTHON_ENGINE: { health(): Promise<{ready?: boolean; engine?: string; strategy?: string}>; evaluate(payload: Record<string, unknown>): Promise<Record<string, unknown>> };
  BOT_CONTROLLER: { idFromName(name: string): unknown; get(id: unknown): {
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
    const [wallet,positions,spotOrders,spotOcoOrders,spotTpslOrders,linearOrders,permissions] = await Promise.all([
      bybitGet(credentials,"/v5/account/wallet-balance",{accountType:"UNIFIED"}),
      bybitGet(credentials,"/v5/position/list",{category:"linear",settleCoin:"USDT"}),
      bybitGet(credentials,"/v5/order/realtime",{category:"spot",openOnly:"0",orderFilter:"Order",limit:"50"}),
      bybitGet(credentials,"/v5/order/realtime",{category:"spot",orderFilter:"OcoOrder",limit:"50"}),
      bybitGet(credentials,"/v5/order/realtime",{category:"spot",orderFilter:"tpslOrder",limit:"50"}),
      bybitGet(credentials,"/v5/order/realtime",{category:"linear",openOnly:"0",orderFilter:"Order",limit:"50"}),
      readBybitPermissions(credentials)
    ]);
    const account = wallet.result?.list?.[0] ?? {};
    const coins = Array.isArray(account.coin) ? account.coin : [];
    const positionsRows = Array.isArray(positions.result?.list) ? positions.result.list : [];
    const orderRows = [...(spotOrders.result?.list ?? []),...(spotOcoOrders.result?.list ?? []),...(spotTpslOrders.result?.list ?? []),...(linearOrders.result?.list ?? [])];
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


class BybitApiRejection extends Error {
  code: number;
  constructor(code: number, message: string) { super(message); this.code = code; }
}
class SubmissionGuardRejected extends Error {}
async function bybitPost(
  credentials: DemoCredentials,
  path: string,
  body: Record<string, unknown>,
  guard?: () => boolean
): Promise<BybitEnvelope> {
  const timestamp = String(Date.now());
  const recvWindow = "5000";
  const payload = JSON.stringify(body);
  const signature = hex(await mac(credentials.apiSecret, timestamp + credentials.apiKey + recvWindow + payload));
  // Check again after asynchronous signing and immediately before sending the order.
  if (guard && !guard()) throw new SubmissionGuardRejected("Bot run was stopped before the order request");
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
  if (!response.ok) throw new Error("bybit_http_" + response.status);
  const data = await response.json() as BybitEnvelope;
  if (data.retCode !== 0) throw new BybitApiRejection(Number(data.retCode ?? -1), String(data.retMsg ?? "Bybit rejected request"));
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
  for (const filter of ["OcoOrder", "tpslOrder", "StopOrder"]) {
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
  const terminal = await bybitGet(credentials, "/v5/order/history", {
    category:"spot", symbol, orderId, orderStatus:"Cancelled,Deactivated,Rejected", limit:"10"
  });
  return terminal.result?.list?.[0] ?? null;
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

type BotRuntimeRow = {
  id: number; enabled: number; status: string; run_generation: number; symbol: string; order_notional: string;
  started_at: number | null; updated_at: number; last_tick_at: number | null;
  last_error: string | null; reconciliation_hold: number; daily_date: string | null;
  daily_start_equity: string | null; peak_equity: string | null; account_json: string | null;
};
type BotOrderRow = {
  client_order_id: string; order_id: string | null; symbol: string; side: string;
  quantity: string; status: string; created_at: number; updated_at: number;
  stop_loss: string | null; take_profit: string | null; protection_order_ids: string; protection_state: string; fills_synced: number; filled_quantity: string; average_price: string | null; error: string | null;
};
type BotAccountingRow = {
  net_qty: string; cost_basis: string; realized_pnl: string; fees_json: string; pnl_complete: number;
};

export class BotController extends DurableObject<Env> {
  private ready: Promise<void>;
  constructor(ctx: any, env: Env) {
    super(ctx, env);
    this.ready = ctx.blockConcurrencyWhile(async () => {
      const sql = ctx.storage.sql;
      sql.exec("CREATE TABLE IF NOT EXISTS bot_runtime (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'stopped', run_generation INTEGER NOT NULL DEFAULT 0, symbol TEXT NOT NULL DEFAULT 'BTCUSDT', order_notional TEXT NOT NULL DEFAULT '10', started_at INTEGER, updated_at INTEGER NOT NULL, last_tick_at INTEGER, last_error TEXT, reconciliation_hold INTEGER NOT NULL DEFAULT 0, daily_date TEXT, daily_start_equity TEXT, peak_equity TEXT, account_json TEXT)");
      try { sql.exec("ALTER TABLE bot_runtime ADD COLUMN run_generation INTEGER NOT NULL DEFAULT 0"); } catch {}
      sql.exec("CREATE TABLE IF NOT EXISTS bot_orders (client_order_id TEXT PRIMARY KEY, order_id TEXT, symbol TEXT NOT NULL, side TEXT NOT NULL, quantity TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, stop_loss TEXT, take_profit TEXT, protection_order_ids TEXT NOT NULL DEFAULT '[]', protection_state TEXT NOT NULL DEFAULT 'pending', fills_synced INTEGER NOT NULL DEFAULT 0, filled_quantity TEXT NOT NULL DEFAULT '0', average_price TEXT, error TEXT)");
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN take_profit TEXT"); } catch {}
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN protection_order_ids TEXT NOT NULL DEFAULT '[]'"); } catch {}
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN protection_state TEXT NOT NULL DEFAULT 'pending'"); } catch {}
      try { sql.exec("ALTER TABLE bot_orders ADD COLUMN fills_synced INTEGER NOT NULL DEFAULT 0"); } catch {}
      sql.exec("UPDATE bot_orders SET protection_state='active' WHERE protection_order_ids!='[]' AND protection_state='pending'");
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
  private accounting(): BotAccountingRow { return this.rows<BotAccountingRow>("SELECT * FROM bot_accounting WHERE id=1")[0]; }
  private log(type: string, message: string, payload: unknown = {}): void {
    this.ctx.storage.sql.exec("INSERT INTO bot_events (event_type,message,payload,created_at) VALUES (?,?,?,?)",
      type, message.slice(0, 500), JSON.stringify(payload).slice(0, 8000), Date.now());
  }
  private hold(message: string): void {
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET enabled=0,status='reconciliation_hold',reconciliation_hold=1,run_generation=run_generation+1,last_error=?,updated_at=? WHERE id=1",
      message.slice(0, 500), Date.now());
    this.log("safety_hold", message);
  }
  private isCurrentRun(generation: number): boolean {
    return isRunCurrent(this.runtime(), generation);
  }
  async status(refreshMarket = false): Promise<Record<string, unknown>> {
    await this.ready;
    const state = this.runtime();
    const accounting = this.accounting();
    let account: Record<string, unknown> = {};
    try { account = state.account_json ? JSON.parse(state.account_json) as Record<string, unknown> : {}; } catch {}
    if (refreshMarket && Number(accounting.net_qty) > 0) {
      try {
        const ticker = await bybitPublicGet("/v5/market/tickers", {category:"spot",symbol:state.symbol});
        const price = Number(ticker.result?.list?.[0]?.lastPrice ?? 0);
        if (Number.isFinite(price) && price > 0) {
          account.mark_price = String(price);
          account.updated_at_ms = Date.now();
          this.ctx.storage.sql.exec("UPDATE bot_runtime SET account_json=?,updated_at=? WHERE id=1",
            JSON.stringify(account), Date.now());
        }
      } catch { /* Keep the last known Demo ticker if the public endpoint is unavailable. */ }
    }
    const mark = Number(account.mark_price ?? 0);
    const netQty = Number(accounting.net_qty);
    const costBasis = Number(accounting.cost_basis);
    const unrealized = mark > 0 ? mark * netQty - costBasis : 0;
    return {
      running: state.enabled === 1,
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
        unrealized_pnl_quote: Number.isFinite(unrealized) ? unrealized.toFixed(8) : "0",
        total_pnl_quote: (Number(accounting.realized_pnl) + unrealized).toFixed(8),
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
  async start(config: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    await this.ready;
    const state = this.runtime();
    if (state.reconciliation_hold === 1) throw new Error("Trading is held until the unresolved Demo order is reconciled");
    if (!canBeginStart(state, state.run_generation)) throw new Error("The Demo strategy is already running or stopping");
    const symbol = String(config.symbol ?? "BTCUSDT").trim().toUpperCase();
    if (!/^[A-Z0-9]{5,20}$/.test(symbol) || !symbol.endsWith("USDT")) throw new Error("Use a valid USDT-quoted Spot symbol");
    const rawNotional = String(config.order_notional_usdt ?? "10");
    if (!/^\d{1,3}(\.\d{1,2})?$/.test(rawNotional)) throw new Error("Demo order budget must be a decimal amount");
    const notional = Number(rawNotional);
    if (!Number.isFinite(notional) || notional < 5 || notional > 25) throw new Error("Per-order budget must be between 5 and 25 USDT");
    const credentials = await loadStoredDemo(this.env);
    if (!credentials) throw new Error("Connect a Bybit Demo account first");
    const permissions = await readBybitPermissions(credentials);
    if (!permissions.spotTrade) throw new Error("This Demo API key has no Spot trade permission");
    const reconciled = await this.reconcileOrders(credentials);
    if (!reconciled || this.runtime().reconciliation_hold === 1) throw new Error("Existing orders or protective brackets require reconciliation before Start");
    const pendingProtection = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_state IN ('pending','active') AND CAST(filled_quantity AS REAL)>0")[0]?.count ?? 0;
    const netQtyBeforeStart = Number(this.accounting().net_qty);
    if (!canChangeSymbol(state.symbol, symbol, netQtyBeforeStart, pendingProtection)) {
      throw new Error("The previous bot position or its OCO bracket must finish on " + state.symbol + " before changing symbols");
    }
    const [normalOrders, tpslOrders, ocoOrders, stopOrders] = await Promise.all([
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"Order",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"tpslOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"OcoOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"StopOrder",limit:"50"})
    ]);
    const managedOrderIds = new Set<string>();
    for (const order of this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested')")) {
      managedOrderIds.add(order.client_order_id);
      if (order.order_id) managedOrderIds.add(order.order_id);
    }
    const managedProtectionIds = new Set<string>();
    for (const row of this.rows<{protection_order_ids:string}>("SELECT protection_order_ids FROM bot_orders")) {
      try { for (const id of JSON.parse(row.protection_order_ids || "[]") as string[]) managedProtectionIds.add(id); } catch {}
    }
    const protectionOrders = [...tpslOrders, ...ocoOrders, ...stopOrders];
    if (hasForeignOpenOrders(normalOrders, protectionOrders, managedOrderIds, managedProtectionIds)) {
      throw new Error("Close unrelated open Spot orders across the Demo account before starting the bot");
    }
    const market = await bybitPublicGet("/v5/market/instruments-info", { category: "spot", symbol });
    const instrument = market.result?.list?.[0];
    if (!instrument || instrument.status !== "Trading") throw new Error("The requested Spot market is not active on Bybit Demo");
    const wallet = await bybitGet(credentials, "/v5/account/wallet-balance", { accountType: "UNIFIED" });
    const account = wallet.result?.list?.[0] ?? {};
    const equity = Number(account.totalEquity ?? 0);
    if (!Number.isFinite(equity) || equity <= 0) throw new Error("Demo account equity is unavailable");
    const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
    if (active > 0) throw new Error("An existing bot order or incomplete fill history must be reconciled before Start");
    const latestEntry = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE side='Buy' AND CAST(filled_quantity AS REAL)>0 ORDER BY created_at DESC LIMIT 1")[0];
    let latestProtectionIds: string[] = [];
    try { latestProtectionIds = JSON.parse(latestEntry?.protection_order_ids || "[]") as string[]; } catch {}
    if (Number(this.accounting().net_qty) > 1e-10 && (latestEntry?.protection_state !== "active" || latestProtectionIds.length === 0)) {
      throw new Error("The existing Demo position has no verified full-size TP/SL protection yet");
    }
    const latest = this.runtime();
    if (!canBeginStart(latest, state.run_generation)) {
      throw new Error("Bot state changed while Start was validating; retry after the current transition finishes");
    }
    const today = new Date().toISOString().slice(0, 10);
    const dailyStart = latest.daily_date === today && latest.daily_start_equity ? Number(latest.daily_start_equity) : equity;
    const peak = latest.peak_equity ? Math.max(Number(latest.peak_equity), equity) : equity;
    const generation = latest.run_generation + 1;
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET enabled=?,status=?,run_generation=?,symbol=?,order_notional=?,started_at=?,updated_at=?,last_error=NULL,reconciliation_hold=0,daily_date=?,daily_start_equity=?,peak_equity=? WHERE id=1 AND enabled=0 AND run_generation=?",
      1, "running", generation, symbol, rawNotional, Date.now(), Date.now(), today, String(dailyStart), String(peak), latest.run_generation);
    this.log("bot_started", "Demo Spot strategy started", {symbol, order_notional_usdt:rawNotional, strategy:"SMA(5/20)"});
    await this.ctx.storage.setAlarm(Date.now() + 1000);
    return this.status();
  }
  async stop(): Promise<Record<string, unknown>> {
    await this.ready;
    const current = this.runtime();
    if (current.status === "stopping") throw new Error("Stop is already in progress");
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET enabled=0,status='stopping',run_generation=run_generation+1,updated_at=? WHERE id=1", Date.now());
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
    } else if (active.length) failures++;
    if (credentials) {
      try {
        const reconciled = await this.reconcileOrders(credentials);
        if (!reconciled) failures++;
      } catch { failures++; }
    }
    const remaining = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
    const botQty = Number(this.accounting().net_qty);
    const latestEntry = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE side='Buy' AND CAST(filled_quantity AS REAL)>0 ORDER BY created_at DESC LIMIT 1")[0];
    let protectionIds: string[] = [];
    try { protectionIds = JSON.parse(latestEntry?.protection_order_ids || "[]") as string[]; } catch {}
    const pendingProtection = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_state='pending' AND CAST(filled_quantity AS REAL)>0")[0]?.count ?? 0;
    const activeProtection = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_state='active' AND CAST(filled_quantity AS REAL)>0")[0]?.count ?? 0;
    const unresolvedProtection = pendingProtection > 0 ||
      (!credentials && activeProtection > 0) ||
      (botQty > 1e-10 && (!credentials || latestEntry?.protection_state !== "active" || protectionIds.length === 0));
    if (failures || remaining > 0 || unresolvedProtection || this.runtime().reconciliation_hold === 1) {
      this.hold("Stop could not confirm all orders terminal and full-size TP/SL protection for bot-owned inventory; reconcile before restarting");
    }
    else {
      this.ctx.storage.sql.exec("UPDATE bot_runtime SET status='stopped',last_error=NULL,updated_at=? WHERE id=1", Date.now());
      this.log("bot_stopped", "New entries disabled; managed orders are terminal");
    }
    return this.status();
  }
  async cancelOrder(clientOrderId: string): Promise<Record<string, unknown>> {
    await this.ready;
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
    return this.status();
  }
  async reconcile(): Promise<Record<string, unknown>> {
    await this.ready;
    const credentials = await loadStoredDemo(this.env);
    if (!credentials) throw new Error("Bybit Demo account is not connected");
    const reconciled = await this.reconcileOrders(credentials);
    const state = this.runtime();
    const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
    const recoverable = String(state.last_error ?? "").includes("submission outcome is ambiguous") ||
      String(state.last_error ?? "").includes("did not return the submitted order") ||
      String(state.last_error ?? "").includes("Managed orders are not all confirmed terminal after Stop");
    const pendingProtection = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_state IN ('pending','active') AND CAST(filled_quantity AS REAL)>0")[0]?.count ?? 0;
    const latestEntry = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE side='Buy' AND CAST(filled_quantity AS REAL)>0 ORDER BY created_at DESC LIMIT 1")[0];
    let latestProtectionIds: string[] = [];
    try { latestProtectionIds = JSON.parse(latestEntry?.protection_order_ids || "[]") as string[]; } catch {}
    const netQty = Number(this.accounting().net_qty);
    const lastError = String(state.last_error ?? "");
    const ocoError = lastError.includes("Spot TP/SL OCO orders are terminal") ||
      lastError.includes("managed Spot TP/SL child order is missing") ||
      lastError.includes("full-size TP/SL protection") ||
      lastError.includes("full-size attached TP/SL OCO protection") ||
      lastError.includes("Spot TP/SL protection remains open") ||
      lastError.includes("TP/SL execution history is incomplete");
    const ocoRecovered = ocoError && reconciled && ((pendingProtection === 0 && netQty <= 1e-10) ||
      (netQty > 1e-10 && latestEntry?.protection_state === "active" && latestProtectionIds.length > 0));
    if (state.reconciliation_hold === 1 && reconciled && (recoverable || ocoRecovered) && active === 0) {
      this.ctx.storage.sql.exec("UPDATE bot_runtime SET reconciliation_hold=0,status='stopped',last_error=NULL,enabled=0,updated_at=? WHERE id=1", Date.now());
      this.log("reconciliation_cleared", "Ambiguous submission was found and reconciled; bot remains stopped");
    }
    return this.status();
  }
  async alarm(): Promise<void> {
    await this.ready;
    const initial = this.runtime();
    if (initial.enabled !== 1) return;
    const generation = initial.run_generation;
    try {
      await this.tick(generation);
    } catch (error) {
      const message = error instanceof Error ? error.message : "unknown_tick_error";
      if (this.isCurrentRun(generation)) {
        this.ctx.storage.sql.exec("UPDATE bot_runtime SET status=CASE WHEN reconciliation_hold=1 THEN 'reconciliation_hold' ELSE 'degraded' END,last_error=?,updated_at=? WHERE id=1 AND enabled=1 AND run_generation=?",
          message.slice(0,500), Date.now(), generation);
        this.log("tick_error", message);
      }
    }
    if (this.isCurrentRun(generation)) await this.ctx.storage.setAlarm(Date.now() + 60_000);
  }
  private async tick(generation: number): Promise<void> {
    let state = this.runtime();
    if (!this.isCurrentRun(generation)) return;
    const credentials = await loadStoredDemo(this.env);
    if (!this.isCurrentRun(generation)) return;
    if (!credentials) { this.hold("Demo credentials are missing"); return; }
    const reconciled = await this.reconcileOrders(credentials);
    if (!reconciled || !this.isCurrentRun(generation)) return;
    if (!(await this.assertNoForeignOrders(credentials))) return;
    if (!this.isCurrentRun(generation)) return;
    state = this.runtime();
    const active = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0)")[0]?.count ?? 0;
    if (active > 0) return;
    const protectedPositions = this.rows<{count:number}>("SELECT COUNT(*) AS count FROM bot_orders WHERE protection_state IN ('pending','active') AND CAST(filled_quantity AS REAL)>0")[0]?.count ?? 0;
    if (protectedPositions > 0 || Number(this.accounting().net_qty) > 1e-10) return;

    const symbol = state.symbol;
    const [tickerResponse, klineResponse, marketResponse, walletResponse] = await Promise.all([
      bybitPublicGet("/v5/market/tickers", {category:"spot",symbol}),
      bybitPublicGet("/v5/market/kline", {category:"spot",symbol,interval:"1",limit:"100"}),
      bybitPublicGet("/v5/market/instruments-info", {category:"spot",symbol}),
      bybitGet(credentials, "/v5/account/wallet-balance", {accountType:"UNIFIED"})
    ]);
    if (!this.isCurrentRun(generation)) return;
    const ticker = tickerResponse.result?.list?.[0];
    const instrument = marketResponse.result?.list?.[0];
    const account = walletResponse.result?.list?.[0] ?? {};
    if (!ticker || !instrument || instrument.status !== "Trading") throw new Error("Bybit market data or active market metadata is unavailable");
    const mark = Number(ticker.lastPrice);
    const ask = Number(ticker.ask1Price);
    const marketTimestamp = Number(tickerResponse.time ?? 0);
    if (!Number.isFinite(mark) || mark <= 0 || !Number.isFinite(marketTimestamp) || marketTimestamp <= 0) {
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
    const totalBase = Math.max(0, Number(baseRow.walletBalance ?? 0));
    const availableQuote = Math.max(0, Number(quoteRow.walletBalance ?? 0) - Number(quoteRow.locked ?? 0));
    let exposureIncomplete = false;
    const grossExposure = coins.filter((coin:any) => coin.coin !== "USDT").reduce((sum:number, coin:any) => {
      const balance = Number(coin.walletBalance ?? 0);
      const value = Number(coin.usdValue ?? 0);
      if (balance > 0 && (!Number.isFinite(value) || value <= 0)) exposureIncomplete = true;
      return sum + (Number.isFinite(value) ? Math.max(0, value) : 0);
    }, 0);
    if (exposureIncomplete) {
      this.hold("A non-cash wallet asset has no reliable USD value; portfolio exposure cannot be validated");
      return;
    }
    const accounting = this.accounting();
    const botQtyValue = Number(accounting.net_qty);
    if (!Number.isFinite(botQtyValue) || botQtyValue < 0) { this.hold("Persisted bot inventory is invalid"); return; }
    const botQty = botQtyValue;
    const lot = instrument.lotSizeFilter ?? {};
    const priceFilter = instrument.priceFilter ?? {};
    const minQty = Number(lot.minOrderQty ?? 0);
    const externalQty = Math.max(0, totalBase - botQty);
    const openPositions = botQty > 0 || externalQty >= minQty ? 1 : 0;
    if (botQty > totalBase + Math.max(minQty / 10, 1e-10)) {
      this.hold("Exchange Spot inventory is below the bot's persisted position; manual reconciliation required");
      return;
    }
    const equity = Number(account.totalEquity ?? 0);
    if (!Number.isFinite(equity) || equity <= 0) throw new Error("Demo equity is unavailable");
    const today = new Date().toISOString().slice(0,10);
    let dailyStart = Number(state.daily_start_equity ?? equity);
    let peak = Math.max(Number(state.peak_equity ?? equity), equity);
    if (state.daily_date !== today) dailyStart = equity;
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET daily_date=?,daily_start_equity=?,peak_equity=?,last_tick_at=?,updated_at=? WHERE id=1",
      today, String(dailyStart), String(peak), Date.now(), Date.now());
    const accountSnapshot = {
      updated_at_ms: Date.now(), mark_price: String(mark), equity: String(equity),
      available_balance: String(availableQuote), position_qty: String(botQty),
      daily_start_equity: String(dailyStart), peak_equity: String(peak),
      gross_exposure: String(grossExposure), open_positions: openPositions
    };
    const marketSnapshot = {
      active: instrument.status === "Trading",
      qty_step: String(lot.basePrecision ?? lot.qtyStep ?? ""),
      min_qty: String(lot.minOrderQty ?? ""),
      min_notional: String(lot.minOrderAmt ?? "0"),
      tick_size: String(priceFilter.tickSize ?? ""),
      ask_price: String(ask)
    };
    const decision = await this.env.PYTHON_ENGINE.evaluate({
      account_mode:"demo", market_type:"spot", symbol,
      market_data_timestamp_ms:marketTimestamp, market:marketSnapshot,
      bars, account:accountSnapshot, config:{order_notional_usdt:state.order_notional}
    });
    if (!this.isCurrentRun(generation)) return;
    const accountJson = {
      equity:String(equity), available_usdt:String(availableQuote), mark_price:String(mark),
      base_coin:baseCoin, base_balance:String(totalBase), bot_position_qty:accounting.net_qty,
      daily_start_equity:String(dailyStart), peak_equity:String(peak),
      strategy_signal:decision.signal ?? null, strategy_reason:decision.reason ?? null,
      market_timestamp_ms:marketTimestamp, updated_at_ms:Date.now()
    };
    this.ctx.storage.sql.exec("UPDATE bot_runtime SET account_json=?,last_tick_at=?,last_error=NULL,status='running',updated_at=? WHERE id=1 AND enabled=1 AND run_generation=? AND reconciliation_hold=0",
      JSON.stringify(accountJson), Date.now(), Date.now(), generation);
    if (decision.allowed !== true) {
      this.log("strategy_hold", String(decision.reason ?? "No trade proposal"), {signal:decision.signal ?? null});
      return;
    }
    if (decision.symbol !== symbol || decision.signal !== "buy") {
      this.log("strategy_hold", String(decision.reason ?? "No supported entry proposal"), {signal:decision.signal ?? null});
      return;
    }
    const quantity = String(decision.quantity ?? "");
    const qtyNumber = Number(quantity);
    if (!Number.isFinite(qtyNumber) || qtyNumber <= 0 || qtyNumber * mark > 25.01) {
      this.hold("Python engine proposal exceeded the hard order-size boundary");
      return;
    }
    const barTimestamp = Number(bars[bars.length - 1]?.timestamp_ms ?? 0);
    if (!Number.isFinite(barTimestamp) || barTimestamp <= 0) return;
    const side = "Buy";
    const clientOrderId = "ATB" + symbol.slice(0,8) + String(barTimestamp) + "B";
    if (this.rows("SELECT client_order_id FROM bot_orders WHERE client_order_id=?", clientOrderId).length) return;
    if (!Number.isFinite(ask) || ask <= 0) throw new Error("Best ask is unavailable");
    const configuredBudget = Number(state.order_notional);
    const effectiveBudget = Math.min(25, configuredBudget, equity * 0.20, availableQuote);
    const executableNotional = qtyNumber * ask;
    if (!withinNotionalCap(qtyNumber, ask, effectiveBudget, 25)) {
      this.log("strategy_hold", "Entry skipped because the executable ask exceeds the configured or account risk budget", {
        quantity, ask:String(ask), executable_notional_usdt:String(executableNotional), max_notional_usdt:String(effectiveBudget)
      });
      return;
    }
    if (Math.abs(ask - mark) / mark > 0.0025) {
      this.log("strategy_hold", "Entry skipped because the ask deviates more than 0.25% from the latest traded price", {
        mark:String(mark), ask:String(ask)
      });
      return;
    }
    const stopLoss = String(decision.stop_loss_price ?? "");
    const stopPrice = Number(stopLoss);
    if (!Number.isFinite(stopPrice) || stopPrice <= 0 || stopPrice >= ask) {
      this.hold("Protective Stop Loss failed pre-trade validation");
      return;
    }
    const takeProfit = String(decision.take_profit_price ?? "");
    const takePrice = Number(takeProfit);
    if (!Number.isFinite(takePrice) || takePrice <= ask) {
      this.hold("Protective Take Profit failed pre-trade validation");
      return;
    }
    const stopDistance = (ask - stopPrice) / ask;
    const takeDistance = (takePrice - ask) / ask;
    if (stopDistance < 0.015 || stopDistance > 0.025 || takeDistance < 0.03 || takeDistance > 0.05) {
      this.hold("TP/SL distances do not preserve the approved 2% stop and 4% take-profit from the actual entry price");
      return;
    }
    const orderBody: Record<string, unknown> = {
      category:"spot", symbol, side, orderType:"Limit", qty:quantity,
      price:String(ask), timeInForce:"IOC", orderLinkId:clientOrderId,
      stopLoss, slOrderType:"Market",
      takeProfit, tpOrderType:"Market"
    };
    if (!this.isCurrentRun(generation)) return;
    this.ctx.storage.sql.exec("INSERT INTO bot_orders (client_order_id,symbol,side,quantity,status,created_at,updated_at,stop_loss,take_profit,protection_order_ids,filled_quantity) VALUES (?,?,?,?,'submitting',?,?,?,?, '[]','0')",
      clientOrderId, symbol, side, quantity, Date.now(), Date.now(), stopLoss, takeProfit);
    this.log("order_submitting", "Risk-approved Bybit Demo order submitted", {client_order_id:clientOrderId,side,quantity,symbol});
    try {
      const result = await bybitPost(credentials, "/v5/order/create", orderBody, () => this.isCurrentRun(generation));
      const orderId = String(result.result?.orderId ?? "");
      if (!orderId) throw new Error("Bybit acknowledged order without returning orderId");
      this.ctx.storage.sql.exec("UPDATE bot_orders SET order_id=?,status='accepted',updated_at=? WHERE client_order_id=?",
        orderId, Date.now(), clientOrderId);
      this.log("order_accepted", "Bybit Demo accepted the order; awaiting exchange confirmation", {client_order_id:clientOrderId,order_id:orderId});
      if (!this.isCurrentRun(generation)) {
        try { await bybitPost(credentials, "/v5/order/cancel", {category:"spot",symbol,orderId}); } catch {}
        await this.reconcileOrder(credentials, clientOrderId);
        return;
      }
      await this.reconcileOrder(credentials, clientOrderId);
    } catch (error) {
      if (error instanceof SubmissionGuardRejected) {
        this.ctx.storage.sql.exec("UPDATE bot_orders SET status='cancelled',error='submission_aborted_by_stop',updated_at=? WHERE client_order_id=?",
          Date.now(), clientOrderId);
        this.log("order_submission_aborted", "Stop or a safety hold invalidated the pending order before the Bybit request was sent", {client_order_id:clientOrderId});
      } else if (error instanceof BybitApiRejection) {
        this.ctx.storage.sql.exec("UPDATE bot_orders SET status='rejected',error=?,updated_at=? WHERE client_order_id=?",
          error.message.slice(0,300), Date.now(), clientOrderId);
        this.log("order_rejected", error.message, {client_order_id:clientOrderId,code:error.code});
      } else {
        this.ctx.storage.sql.exec("UPDATE bot_orders SET status='unknown',error=?,updated_at=? WHERE client_order_id=?",
          error instanceof Error ? error.message.slice(0,300) : "unknown_submit_outcome", Date.now(), clientOrderId);
        this.hold("Order submission outcome is ambiguous; reconcile by orderLinkId before any retry");
      }
    }
  }
  private async reconcileOrders(credentials: DemoCredentials): Promise<boolean> {
    const generation = this.runtime().run_generation;
    const active = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested') OR (status IN ('filled','cancelled') AND fills_synced=0) ORDER BY created_at ASC");
    for (const order of active) {
      await this.reconcileOrder(credentials, order.client_order_id);
      if (this.runtime().run_generation !== generation) return false;
    }
    const protectionOk = await this.reconcileProtectionOrders(credentials);
    return protectionOk && this.runtime().run_generation === generation;
  }
  private async reconcileOrder(credentials: DemoCredentials, clientOrderId: string): Promise<void> {
    const local = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE client_order_id=?", clientOrderId)[0];
    if (!local) return;
    let response: BybitEnvelope;
    try {
      response = await bybitGet(credentials, "/v5/order/realtime", {
        category:"spot", symbol:local.symbol, orderLinkId:clientOrderId
      });
    } catch (error) {
      if (Date.now() - local.created_at > 20_000) this.hold("Unable to reconcile an order against Bybit Demo");
      throw error;
    }
    let order = response.result?.list?.[0];
    if (!order) {
      const history = await bybitGet(credentials, "/v5/order/history", {
        category:"spot", symbol:local.symbol, orderLinkId:clientOrderId
      });
      order = history.result?.list?.[0];
    }
    if (!order) {
      if (Date.now() - local.created_at > 20_000) this.hold("Order submission remains ambiguous after querying Bybit realtime and history");
      return;
    }
    const fills = await bybitGetAll(credentials, "/v5/execution/list", {
      category:"spot", symbol:local.symbol, orderLinkId:clientOrderId, limit:"100"
    });
    for (const fill of fills) this.persistFill(local, fill);
    const filled = Number(order.cumExecQty ?? 0);
    const recordedFills = this.rows<{quantity:string}>("SELECT quantity FROM bot_fills WHERE client_order_id=?", clientOrderId);
    const recordedQty = recordedFills.reduce((sum:number, fill) => sum + Number(fill.quantity), 0);
    const fillsSynced = filled <= 1e-10 || recordedQty + 1e-8 >= filled;
    this.ctx.storage.sql.exec("UPDATE bot_orders SET fills_synced=? WHERE client_order_id=?", fillsSynced ? 1 : 0, clientOrderId);
    if (!fillsSynced) {
      if (Date.now() - local.created_at > 20_000) {
        this.hold("Bybit execution history does not yet account for all reported filled quantity");
      }
      return;
    }
    const status = String(order.orderStatus ?? "unknown");
    const mapped = status === "New" ? "open" :
      status === "PartiallyFilled" ? "partially_filled" :
      status === "Filled" ? "filled" :
      ["Cancelled","Deactivated","PartiallyFilledCanceled"].includes(status) ? "cancelled" :
      status === "Rejected" ? "rejected" : "unknown";
    this.ctx.storage.sql.exec("UPDATE bot_orders SET order_id=?,status=?,filled_quantity=?,average_price=?,updated_at=?,error=NULL WHERE client_order_id=?",
      String(order.orderId ?? local.order_id ?? ""), mapped, String(order.cumExecQty ?? "0"),
      String(order.avgPrice ?? ""), Date.now(), clientOrderId);
    if (local.side === "Buy" && filled > 0) {
      await this.ensureProtectionOrders(credentials, local, order);
      if (this.runtime().reconciliation_hold === 1) return;
    }
    this.log("order_reconciled", "Bybit Demo order state and fills reconciled", {client_order_id:clientOrderId,status:mapped,filled_quantity:String(order.cumExecQty ?? "0")});
  }
  private async assertNoForeignOrders(credentials: DemoCredentials): Promise<boolean> {
    const [normal, tpsl, oco, stop] = await Promise.all([
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"Order",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"tpslOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"OcoOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",orderFilter:"StopOrder",limit:"50"})
    ]);
    const managedOrderIds = new Set<string>();
    for (const order of this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE status IN ('submitting','unknown','accepted','open','partially_filled','cancel_requested')")) {
      managedOrderIds.add(order.client_order_id);
      if (order.order_id) managedOrderIds.add(order.order_id);
    }
    const managedProtectionIds = new Set<string>();
    for (const row of this.rows<{protection_order_ids:string}>("SELECT protection_order_ids FROM bot_orders")) {
      try { for (const id of JSON.parse(row.protection_order_ids || "[]") as string[]) managedProtectionIds.add(id); } catch {}
    }
    if (hasForeignOpenOrders(normal, [...tpsl,...oco,...stop], managedOrderIds, managedProtectionIds)) {
      this.hold("An unmanaged Spot order appeared on the Demo account, including another symbol; automatic trading paused");
      return false;
    }
    return true;
  }
  private async ensureProtectionOrders(credentials: DemoCredentials, parent: BotOrderRow, venueOrder: any): Promise<void> {
    const generation = this.runtime().run_generation;
    const known = this.rows<{protection_order_ids:string;protection_state:string}>("SELECT protection_order_ids,protection_state FROM bot_orders WHERE client_order_id=?", parent.client_order_id)[0];
    if (known?.protection_state === "active" || known?.protection_state === "closed" ||
        (known?.protection_order_ids && known.protection_order_ids !== "[]")) return;
    const filledQty = Number(venueOrder.cumExecQty ?? parent.filled_quantity ?? 0);
    const positionQty = Number(this.accounting().net_qty);
    if (!Number.isFinite(filledQty) || filledQty <= 0 || !Number.isFinite(positionQty) || positionQty < 0) return;
    const [tpslRealtime, ocoRealtime, stopRealtime, tpslHistory, ocoHistory, stopHistory, tpslTerminal, ocoTerminal, stopTerminal, market] = await Promise.all([
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol:parent.symbol,orderFilter:"tpslOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol:parent.symbol,orderFilter:"OcoOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/realtime", {category:"spot",symbol:parent.symbol,orderFilter:"StopOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/history", {category:"spot",symbol:parent.symbol,orderFilter:"tpslOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/history", {category:"spot",symbol:parent.symbol,orderFilter:"OcoOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/history", {category:"spot",symbol:parent.symbol,orderFilter:"StopOrder",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/history", {category:"spot",symbol:parent.symbol,orderFilter:"tpslOrder",orderStatus:"Cancelled,Deactivated,Rejected",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/history", {category:"spot",symbol:parent.symbol,orderFilter:"OcoOrder",orderStatus:"Cancelled,Deactivated,Rejected",limit:"50"}),
      bybitGetAll(credentials, "/v5/order/history", {category:"spot",symbol:parent.symbol,orderFilter:"StopOrder",orderStatus:"Cancelled,Deactivated,Rejected",limit:"50"}),
      bybitPublicGet("/v5/market/instruments-info", {category:"spot",symbol:parent.symbol})
    ]);
    if (this.runtime().run_generation !== generation) return;
    const all = new Map<string,any>();
    for (const item of [...tpslRealtime,...ocoRealtime,...stopRealtime,...tpslHistory,...ocoHistory,...stopHistory,...tpslTerminal,...ocoTerminal,...stopTerminal]) {
      const id = String(item.orderId ?? "");
      if (id) all.set(id,item);
    }
    const lot = market.result?.list?.[0]?.lotSizeFilter ?? {};
    const step = Number(lot.basePrecision ?? lot.qtyStep ?? 0);
    if (!Number.isFinite(step) || step <= 0) {
      this.hold("Bybit Spot quantity precision is unavailable; TP/SL coverage cannot be validated");
      return;
    }
    const targetQty = positionQty > 1e-10 ? positionQty : filledQty;
    const quantityTolerance = Math.max(step / 2, 1e-12);
    if (positionQty > filledQty + quantityTolerance) {
      this.hold("Persisted bot inventory exceeds the filled entry quantity; TP/SL association is unsafe");
      return;
    }
    const candidates = Array.from(all.values()).filter((item:any) => {
      const created = Number(item.createdTime ?? 0);
      const qty = Number(item.qty ?? 0);
      return item.side === "Sell" && Number.isFinite(created) &&
        created >= parent.created_at - 10_000 &&
        protectionCoversQuantity(qty, targetQty, step) &&
        protectionCoversQuantity(targetQty, qty, step);
    });
    const stopPrice = Number(parent.stop_loss ?? venueOrder.stopLoss ?? 0);
    const takePrice = Number(parent.take_profit ?? venueOrder.takeProfit ?? 0);
    const closeEnough = (value:number, expected:number) => Number.isFinite(value) && expected > 0 &&
      Math.abs(value - expected) <= Math.max(expected * 0.001, 1e-8);
    const isStop = (item:any) => closeEnough(Number(item.triggerPrice ?? 0), stopPrice) ||
      closeEnough(Number(item.stopLoss ?? 0), stopPrice);
    const isTake = (item:any) => closeEnough(Number(item.triggerPrice ?? 0), takePrice) ||
      closeEnough(Number(item.takeProfit ?? 0), takePrice);
    const hasStop = candidates.some(isStop);
    const hasTake = candidates.some(isTake);
    const matched = candidates.filter((item:any) => isStop(item) || isTake(item));
    const ids = Array.from(new Set(matched.map((item:any) => String(item.orderId ?? "")).filter((id:string) => id.length > 0)));
    if (hasStop && hasTake && ids.length > 0 && ids.length <= 2) {
      if (this.runtime().run_generation !== generation) return;
      this.ctx.storage.sql.exec("UPDATE bot_orders SET protection_order_ids=?,protection_state='active',updated_at=? WHERE client_order_id=?",
        JSON.stringify(ids), Date.now(), parent.client_order_id);
      this.log("protection_confirmed", "Bybit Demo Spot TP/SL OCO orders confirmed for the full bot-owned inventory", {
        client_order_id:parent.client_order_id, protection_order_ids:ids, protected_quantity:String(targetQty)
      });
    } else if (Date.now() - parent.created_at > 20_000) {
      this.hold("Bybit accepted the Spot entry but full-size attached TP/SL OCO protection could not be verified");
    }
  }
  private async reconcileProtectionOrders(credentials: DemoCredentials): Promise<boolean> {
    const generation = this.runtime().run_generation;
    const parents = this.rows<BotOrderRow>(
      "SELECT * FROM bot_orders WHERE side='Buy' AND CAST(filled_quantity AS REAL)>0 AND protection_state IN ('pending','active') ORDER BY created_at ASC"
    );
    for (let parent of parents) {
      let ids: string[] = [];
      try { ids = JSON.parse(parent.protection_order_ids || "[]") as string[]; } catch {}
      if (parent.protection_state === "pending" || ids.length === 0) {
        if (parent.fills_synced !== 1) return false;
        const realtime = await bybitGet(credentials, "/v5/order/realtime", {
          category:"spot", symbol:parent.symbol, orderLinkId:parent.client_order_id
        });
        let venueOrder = realtime.result?.list?.[0];
        if (!venueOrder) {
          const history = await bybitGet(credentials, "/v5/order/history", {
            category:"spot", symbol:parent.symbol, orderLinkId:parent.client_order_id
          });
          venueOrder = history.result?.list?.[0];
        }
        if (!venueOrder) {
          if (Date.now() - parent.created_at > 20_000) {
            this.hold("Filled Spot entry cannot be found while verifying its TP/SL bracket");
          }
          return false;
        }
        await this.ensureProtectionOrders(credentials, parent, venueOrder);
        if (this.runtime().run_generation !== generation) return false;
        parent = this.rows<BotOrderRow>("SELECT * FROM bot_orders WHERE client_order_id=?", parent.client_order_id)[0] ?? parent;
        try { ids = JSON.parse(parent.protection_order_ids || "[]") as string[]; } catch { ids = []; }
        if (ids.length === 0 || parent.protection_state !== "active") return false;
      }
      let allTerminal = true;
      for (const id of ids) {
        const child = await bybitFindProtectionOrder(credentials, parent.symbol, id);
        if (!child) {
          this.hold("A managed Spot TP/SL child order is missing from Bybit realtime and history");
          return false;
        }
        const fills = await bybitGetAll(credentials, "/v5/execution/list", {
          category:"spot", symbol:parent.symbol, orderId:id, limit:"100"
        });
        for (const fill of fills) {
          this.persistFill(parent, fill);
          if (this.runtime().run_generation !== generation) return false;
        }
        const childCumQty = Number(child.cumExecQty ?? 0);
        const childRecorded = this.rows<{quantity:string}>("SELECT quantity FROM bot_fills WHERE order_id=?", id);
        const childRecordedQty = childRecorded.reduce((sum:number, fill) => sum + Number(fill.quantity), 0);
        const childFillsSynced = childCumQty <= 1e-10 || childRecordedQty + 1e-8 >= childCumQty;
        const status = String(child.orderStatus ?? "unknown");
        if (!childFillsSynced) {
          const created = Number(child.createdTime ?? parent.created_at);
          if (Date.now() - created > 20_000) {
            this.hold("Bybit TP/SL execution history is incomplete; position accounting is held");
            return false;
          }
          allTerminal = false;
        }
        if (!["Filled","Cancelled","Deactivated","Rejected","PartiallyFilledCanceled"].includes(status)) allTerminal = false;
      }
      const netQty = Number(this.accounting().net_qty);
      if (allTerminal && netQty <= 1e-10) {
        this.ctx.storage.sql.exec("UPDATE bot_orders SET protection_order_ids='[]',protection_state='closed',updated_at=? WHERE client_order_id=?",
          Date.now(), parent.client_order_id);
        this.log("protection_closed", "Bybit Demo OCO bracket is terminal and bot inventory is flat", {
          client_order_id:parent.client_order_id, protection_order_ids:ids
        });
      } else if (allTerminal && netQty > 1e-10) {
        this.hold("Spot TP/SL OCO orders are terminal but bot-owned inventory remains; manual reconciliation required");
        return false;
      } else if (!allTerminal && netQty <= 1e-10) {
        this.hold("Spot TP/SL protection remains open after bot inventory reached zero; possible orphan order");
        return false;
      }
    }
    return this.runtime().run_generation === generation;
  }
  private persistFill(local: BotOrderRow, fill: any): void {
    const execId = String(fill.execId ?? "");
    if (!execId || this.rows("SELECT exec_id FROM bot_fills WHERE exec_id=?", execId).length) return;
    const quantity = Number(fill.execQty ?? 0);
    const price = Number(fill.execPrice ?? 0);
    const value = Number(fill.execValue ?? quantity * price);
    const fee = Number(fill.execFee ?? 0);
    const feeCurrency = String(fill.feeCurrency ?? "");
    const side = String(fill.side ?? local.side);
    const execTime = Number(fill.execTime ?? Date.now());
    if (![quantity,price,value,fee,execTime].every(Number.isFinite) || quantity <= 0 || price <= 0 || value < 0 || fee < 0) {
      this.hold("Bybit returned an invalid execution record");
      return;
    }
    this.ctx.storage.sql.exec("INSERT OR IGNORE INTO bot_fills (exec_id,client_order_id,order_id,symbol,side,quantity,price,value,fee,fee_currency,exec_time) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
      execId, local.client_order_id, String(fill.orderId ?? local.order_id ?? ""), local.symbol, side,
      String(fill.execQty), String(fill.execPrice), String(fill.execValue ?? value), String(fill.execFee ?? "0"), feeCurrency, execTime);
    const current = this.accounting();
    let netQty = Number(current.net_qty);
    let costBasis = Number(current.cost_basis);
    let realized = Number(current.realized_pnl);
    let complete = current.pnl_complete === 1;
    let fees: Record<string,number> = {};
    try { fees = JSON.parse(current.fees_json || "{}") as Record<string,number>; } catch {}
    if (feeCurrency) fees[feeCurrency] = (fees[feeCurrency] ?? 0) + fee;
    const base = local.symbol.endsWith("USDT") ? local.symbol.slice(0,-4) : "";
    const quote = "USDT";
    if (side === "Buy") {
      netQty += quantity - (feeCurrency === base ? fee : 0);
      costBasis += value + (feeCurrency === quote ? fee : 0);
      if (feeCurrency && feeCurrency !== base && feeCurrency !== quote) complete = false;
    } else {
      const quantityOut = quantity + (feeCurrency === base ? fee : 0);
      if (quantityOut > netQty + 1e-8) {
        this.hold("Exchange sell fill exceeds bot-owned inventory; manual reconciliation required");
        complete = false;
      } else {
        const matched = Math.min(netQty, quantityOut);
        const averageCost = netQty > 0 ? costBasis / netQty : 0;
        realized += value - (feeCurrency === quote ? fee : 0) - averageCost * matched;
        netQty = Math.max(0, netQty - matched);
        costBasis = Math.max(0, costBasis - averageCost * matched);
      }
      if (feeCurrency && feeCurrency !== base && feeCurrency !== quote) complete = false;
    }
    if (!feeCurrency && fee > 0) complete = false;
    this.ctx.storage.sql.exec("UPDATE bot_accounting SET net_qty=?,cost_basis=?,realized_pnl=?,fees_json=?,pnl_complete=? WHERE id=1",
      netQty.toFixed(12), costBasis.toFixed(8), realized.toFixed(8), JSON.stringify(fees), complete ? 1 : 0);
    this.log("fill_recorded", "Actual Bybit Demo execution and fee recorded", {
      exec_id:execId,side,quantity:String(fill.execQty),price:String(fill.execPrice),fee:String(fill.execFee ?? "0"),fee_currency:feeCurrency
    });
  }
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url), path = url.pathname;
    if (path.startsWith("/api/bot/")) {
      const secret = env.APP_ACCESS_PASSWORD;
      if (!secret || secret.length < 16 || !env.AUTH_DB) return secure(json({error:"authentication_not_configured"},503));
      if (!(await validSession(req,secret))) return secure(json({error:"unauthorized"},401));
      const controller = env.BOT_CONTROLLER.get(env.BOT_CONTROLLER.idFromName(await ownerKey(env)));
      if (path === "/api/bot/status") {
        if (req.method !== "GET") return secure(json({error:"method_not_allowed"},405,{Allow:"GET"}));
        return secure(json(await controller.status(true)));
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
  }
};