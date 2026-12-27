import "./styles.css";

type Session = { authenticated: true; email: string };
type Health = {
  status?: string;
  trading_engine?: string;
  execution?: string;
  demo_exchange?: string;
  demo_trading?: boolean;
  bot_status?: string;
  bot_last_error?: string | null;
  reconciliation_hold?: boolean;
};
type DemoAccount = { connected?: boolean; permissions?: {spotTrade:boolean|null;contractTrade:boolean|null;verified:boolean}; account?: { totalEquity?: string; totalWalletBalance?: string; coins?: {coin:string;walletBalance:string}[] }; positions?: {symbol:string;side:string;size:string;unrealisedPnl:string}[]; openOrders?: {symbol:string;side:string;orderType:string;qty:string;price:string;orderStatus:string}[]; refreshWarnings?: {endpoint:string;reason:string}[]; error?: string; reason?: string };

const root = document.querySelector<HTMLDivElement>("#app");
if (!root) throw new Error("Missing application root");

const escapeHtml = (value: string) => value.replace(/[&<>"']/g, character =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[character] ?? character)
);

function renderWorkspace(email: string) {
  root!.innerHTML = `
    <main class="app">
      <header class="topbar">
        <a class="brand" href="/" aria-label="Autonomous Trading home"><span class="brand-mark">A<span></span></span><span class="brand-copy"><strong>AUTONOMOUS</strong><small>TRADING SYSTEMS</small></span></a>
        <div class="topbar-meta"><span class="crumb">PRIVATE WORKSPACE <i>/</i> OVERVIEW</span><span class="session-state"><i></i> SECURE SESSION</span><button class="quiet" id="logout" type="button">Sign out</button></div>
      </header>
      <div class="workspace-shell">
        <aside class="control-rail" aria-label="Execution configuration">
          <div class="section-kicker">CONTROL DESK <span>01</span></div>
          <section class="panel config-panel">
            <div class="panel-heading"><div><span class="panel-index">A / CONFIGURATION</span><h1>Execution setup</h1></div><span class="environment-tag">DEMO</span></div>
            <div class="field"><label for="exchange">EXCHANGE</label><select id="exchange" disabled><option value="bybit-demo">Bybit Demo</option><option value="binance-testnet">Binance Testnet</option><option value="okx-demo">OKX Demo Trading</option></select></div>
            <div class="field"><label for="symbol">MARKET / SPOT</label><input id="symbol" type="text" value="BTCUSDT" minlength="5" maxlength="20" pattern="[A-Z0-9]{5,20}" autocapitalize="characters" spellcheck="false" disabled></div>
            <div class="field"><label for="budget">ORDER NOTIONAL <span>USDT</span></label><input id="budget" type="number" min="5" max="25" step="0.01" inputmode="decimal" value="10" placeholder="5–25 USDT" disabled></div>
            <p class="notice" id="notice" role="status">Demo exchange connection is not configured. No orders can be placed.</p>
            <div class="controls">
              <button class="quiet connection-toggle" id="connect" type="button">Hide connection form</button>
              <form id="demo-form" class="demo-form">
                <div class="form-heading"><span class="panel-index">B / EXCHANGE AUTH</span><span class="form-lock">ENCRYPTED STORAGE</span></div>
                <label for="demo-api-key">BYBIT DEMO API KEY</label><input id="demo-api-key" name="apiKey" type="password" autocomplete="off" required maxlength="256">
                <label for="demo-api-secret">BYBIT DEMO API SECRET</label><input id="demo-api-secret" name="apiSecret" type="password" autocomplete="off" required maxlength="256">
                <p class="form-note">Create this key in Bybit Global Demo Trading, not Live, Testnet or Bybit EU. Use HMAC. Enable account read access and Spot Trade only; do not enable transfers or withdrawals. The key is encrypted before storage and is never shown again.</p>
                <button class="primary" id="demo-submit" type="submit">Verify and connect <span>↗</span></button>
              </form>
              <section class="account-data" id="account-data" hidden aria-live="polite">
                <div class="account-heading"><span class="panel-index">C / ACCOUNT SNAPSHOT</span><span class="account-live"><i></i> SYNCED</span></div>
                <div><span>Demo equity</span><strong id="demo-equity">—</strong></div><div><span>Wallet balance</span><strong id="demo-wallet">—</strong></div><div><span>Spot assets</span><strong id="demo-positions">—</strong></div><div><span>Open orders</span><strong id="demo-orders">—</strong></div><div><span>Trade permissions</span><strong id="demo-permissions">—</strong></div>
                <button class="quiet disconnect" id="demo-disconnect" type="button">Disconnect demo account</button>
              </section>
              <div class="action-stack"><div class="secondary-controls"><button id="start" type="button" disabled>Start strategy <span>→</span></button><button id="stop" type="button" disabled>Stop</button></div><button id="reconcile" class="quiet reconcile" type="button" disabled>Reconcile exchange state</button></div>
            </div>
          </section>
          <section class="panel rail-status"><div class="panel-heading compact"><div><span class="panel-index">D / SERVICE HEALTH</span><h2>Connection status</h2></div></div><div class="details"><div><span>Exchange</span><strong id="exchange-status">Not connected</strong></div><div><span>Trading engine</span><strong id="engine-status">Unavailable</strong></div><div><span>Execution</span><strong id="execution-status">Disabled</strong></div></div></section>
        </aside>
        <section class="main-stage" aria-label="Trading overview">
          <section class="overview-heading">
            <div><div class="eyebrow"><span></span> PRIVATE INSTANCE / DEMO ENVIRONMENT</div><h2>Trading overview</h2><p>Live system state, account exposure and execution history. Values appear only when confirmed by connected services.</p></div>
            <div class="status-line"><span class="dot" id="status-dot"></span><div><small>STRATEGY STATUS</small><strong id="bot-status" aria-live="polite">Checking status</strong></div></div>
          </section>
          <section class="overview-context">
            <div><span class="context-label">ACTIVE VENUE</span><strong>BYBIT <i>DEMO SPOT</i></strong></div><div><span class="context-label">STRATEGY MODEL</span><strong>SMA <i>5 / 20</i></strong></div><div><span class="context-label">RISK MODE</span><strong>BOUNDED <i>25 USDT / ORDER</i></strong></div><div><span class="context-label">LAST REFRESH</span><strong id="updated">—</strong></div>
          </section>
          <section class="trading-data" id="trading-data" hidden aria-live="polite">
            <div class="data-section-heading"><div><span class="panel-index">01 / PERFORMANCE</span><h3>Strategy telemetry</h3></div><span class="data-source"><i></i> EXCHANGE-SOURCED</span></div>
            <div class="trading-metrics">
              <article class="metric-card metric-primary"><span>Net PnL</span><strong id="total-pnl">—</strong><small>Realized + unrealized</small></article>
              <article class="metric-card"><span>Realized PnL</span><strong id="realized-pnl">—</strong><small>Closed positions</small></article>
              <article class="metric-card"><span>Unrealized PnL</span><strong id="unrealized-pnl">—</strong><small>Open exposure</small></article>
              <article class="metric-card"><span>Bot position</span><strong id="bot-position">—</strong><small>Managed base quantity</small></article>
              <article class="metric-card"><span>Trading fees</span><strong id="trading-fees">—</strong><small>Recorded by currency</small></article>
              <article class="metric-card"><span>Accounting quality</span><strong id="pnl-quality">—</strong><small>Ledger completeness</small></article>
            </div>
            <div class="journal-panel"><div class="data-section-heading journal-title"><div><span class="panel-index">02 / EXECUTION HISTORY</span><h3>Recent orders &amp; fills</h3></div><span class="journal-caption">LATEST ACTIVITY</span></div><div id="trade-journal" class="trade-journal">No Demo trades yet.</div></div>
          </section>
          <section class="overview-empty" aria-live="polite"><div class="empty-mark"><span></span><i></i></div><span class="panel-index">SYSTEM VIEW / AWAITING DATA</span><h3>Workspace ready for connection</h3><p>Connect the Demo account and confirm the trading engine. Account figures, strategy telemetry and order history will appear here from verified service responses — no sample data is displayed.</p><div class="empty-foot"><span>NO SYNTHETIC METRICS</span><span>PRIVATE / DEMO ONLY</span></div></section>
          <footer class="page-footer"><span>${escapeHtml(email)}</span><span>PRIVATE INSTANCE <i>·</i> <b>DEMO ONLY</b></span></footer>
        </section>
      </div>
    </main>`;

  const botStatus = document.querySelector<HTMLElement>("#bot-status")!;
  const dot = document.querySelector<HTMLElement>("#status-dot")!;
  const notice = document.querySelector<HTMLElement>("#notice")!;
  const exchangeStatus = document.querySelector<HTMLElement>("#exchange-status")!;
  const engineStatus = document.querySelector<HTMLElement>("#engine-status")!;
  const executionStatus = document.querySelector<HTMLElement>("#execution-status")!;
  const updated = document.querySelector<HTMLElement>("#updated")!;
  const connectButton = document.querySelector<HTMLButtonElement>("#connect")!;
  const demoForm = document.querySelector<HTMLFormElement>("#demo-form")!;
  const accountPanel = document.querySelector<HTMLElement>("#account-data")!;
  const demoSubmit = document.querySelector<HTMLButtonElement>("#demo-submit")!;
  const startButton = document.querySelector<HTMLButtonElement>("#start")!;
  const stopButton = document.querySelector<HTMLButtonElement>("#stop")!;
  const reconcileButton = document.querySelector<HTMLButtonElement>("#reconcile")!;
  const budgetInput = document.querySelector<HTMLInputElement>("#budget")!;
  const symbolInput = document.querySelector<HTMLInputElement>("#symbol")!;
  const tradingPanel = document.querySelector<HTMLElement>("#trading-data")!;
  const overviewEmpty = document.querySelector<HTMLElement>(".overview-empty")!;
  let demoReady = false;
  let engineReady = false;
  let botHold = false;
  let polling = false;
  let disposed = false;
  let accountLoading = false;
  let lastDemoAccountRefresh = 0;
  let demoConnectError = "";

  async function checkStatus() {
    if (polling || disposed || document.visibilityState === "hidden") return;
    polling = true;
    try {
      const response = await fetch("/api/health", {
        credentials: "same-origin", cache: "no-store",
        headers: { Accept: "application/json" }
      });
      if (!response.ok) throw new Error("Health check failed");
      const health = await response.json() as Health;
      engineReady = health.trading_engine === "connected";
      demoReady = health.demo_exchange === "connected" && health.demo_trading === true;
      const running = health.execution === "running";
      botHold = health.reconciliation_hold === true;
      budgetInput.disabled = !demoReady || !engineReady || running;
      symbolInput.disabled = !demoReady || !engineReady || running;
      startButton.disabled = !demoReady || !engineReady || running || botHold;
      stopButton.disabled = !running;
      reconcileButton.disabled = !botHold;
      connectButton.hidden = demoReady;
      if (demoReady) demoForm.hidden = true;
      connectButton.textContent = demoForm.hidden ? "Show connection form" : "Hide connection form";
      accountPanel.hidden = !demoReady;
      botStatus.textContent = botHold ? "Safety hold" : health.bot_status === "degraded" ? "Degraded" : running ? "Running" : "Stopped";
      dot.classList.toggle("online", running);
      exchangeStatus.textContent = demoReady ? "Connected · Demo" : "Not connected";
      engineStatus.textContent = engineReady ? "Ready" : "Unavailable";
      executionStatus.textContent = running ? "Running" : "Stopped";
      notice.textContent = demoConnectError || (botHold
        ? "SAFETY HOLD: an order or account state needs reconciliation. Restart is disabled."
        : health.bot_status === "degraded" && health.bot_last_error
          ? "Last cycle failed; the scheduled engine will retry safely: " + health.bot_last_error
        : running
          ? "Bybit Demo strategy is running. Spot only; max 25 USDT/order; exchange OCO exits at 2% stop / 4% take-profit."
          : demoReady && engineReady
            ? "Bybit Demo and Python SMA engine are ready. Start runs a real Demo Spot strategy; no live endpoints are used."
            : demoReady
              ? "Bybit Demo connected. Waiting for the Python strategy engine."
              : "Demo exchange connection is not configured. No orders can be placed.");
      tradingPanel.hidden = !demoReady || !engineReady;
      overviewEmpty.hidden = !tradingPanel.hidden;
      if (demoReady && engineReady) void loadBotData();
      updated.textContent = new Intl.DateTimeFormat(undefined, {
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).format(new Date());
      if (demoReady) void loadDemoAccount();
    } catch {
      botStatus.textContent = "Status unavailable";
      dot.classList.remove("online");
      exchangeStatus.textContent = "Unknown";
      engineStatus.textContent = "Unknown";
      executionStatus.textContent = "Stopped";
      startButton.disabled = true;
      stopButton.disabled = true;
      reconcileButton.disabled = true;
      connectButton.disabled = false;
      accountPanel.hidden = true;
      notice.textContent = "Cannot reach the service. Trading controls remain locked.";
      updated.textContent = "—";
    } finally {
      polling = false;
    }
  }

  async function loadDemoAccount(force = false) {
    if (accountLoading) return;
    if (!force && Date.now() - lastDemoAccountRefresh < 60_000) return;
    accountLoading = true;
    lastDemoAccountRefresh = Date.now();
    try {
      const response = await fetch("/api/demo/account",{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}});
      const data = await response.json() as DemoAccount;
      if (!response.ok) throw new Error(data.reason ?? data.error ?? "account_unavailable");
      if (!data.connected || !data.account) return;
      document.querySelector<HTMLElement>("#demo-equity")!.textContent = data.account.totalEquity ?? "—";
      document.querySelector<HTMLElement>("#demo-wallet")!.textContent = data.account.totalWalletBalance ?? "—";
      document.querySelector<HTMLElement>("#demo-positions")!.textContent = String((data.account.coins ?? []).filter(coin => coin.coin !== "USDT" && Number(coin.walletBalance) > 0).length);
      document.querySelector<HTMLElement>("#demo-orders")!.textContent = String(data.openOrders?.length ?? 0);
      document.querySelector<HTMLElement>("#demo-permissions")!.textContent = data.permissions?.verified
        ? [data.permissions.spotTrade ? "Spot" : "", data.permissions.contractTrade ? "Derivatives" : ""].filter(Boolean).join(" + ") || "No trade permission"
        : "Not exposed by Demo API";
      accountPanel.hidden = false;
      if (data.refreshWarnings?.length) {
        notice.textContent = "Demo balance refreshed; some details are temporarily unavailable: " + data.refreshWarnings.map(item => item.endpoint + " (" + item.reason + ")").join(", ");
      }
    } catch (error) {
      lastDemoAccountRefresh = Date.now() - 30_000;
      const reason = error instanceof Error ? error.message : "account_unavailable";
      notice.textContent = "Demo account is connected, but refresh failed: " + reason;
    }
    finally { accountLoading = false; }
  }

  async function loadBotData() {
    try {
      const responses = await Promise.all([
        fetch("/api/bot/status",{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}}),
        fetch("/api/bot/journal?limit=12",{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}})
      ]);
      if (!responses[0].ok || !responses[1].ok) return;
      const state = await responses[0].json() as any;
      const journal = await responses[1].json() as any;
      const trading = state.trading ?? {};
      document.querySelector<HTMLElement>("#realized-pnl")!.textContent = String(trading.realized_pnl_quote ?? "0") + " USDT";
      document.querySelector<HTMLElement>("#unrealized-pnl")!.textContent = String(trading.unrealized_pnl_quote ?? "0") + " USDT";
      document.querySelector<HTMLElement>("#total-pnl")!.textContent = String(trading.total_pnl_quote ?? "0") + " USDT";
      document.querySelector<HTMLElement>("#bot-position")!.textContent = String(trading.position_qty ?? "0");
      document.querySelector<HTMLElement>("#trading-fees")!.textContent = Object.entries(trading.fees_by_currency ?? {}).map(([currency,amount]) => String(amount) + " " + currency).join(" / ") || "0";
      document.querySelector<HTMLElement>("#pnl-quality")!.textContent = trading.pnl_complete === true ? "Complete" : "Partial";
      const orders = Array.isArray(journal.orders) ? journal.orders : [];
      const fills = Array.isArray(journal.fills) ? journal.fills : [];
      const journalRoot = document.querySelector<HTMLElement>("#trade-journal")!;
      const orderRows = orders.map((order:any) => {
        const cancellable = ["accepted","open","partially_filled","cancel_requested"].includes(String(order.status));
        const cancel = cancellable ? '<button class="journal-cancel" data-cancel="' + escapeHtml(String(order.client_order_id)) + '" type="button">Cancel</button>' : "";
        const error = order.error ? '<div class="journal-error" role="status">' + escapeHtml(String(order.error)) + '</div>' : "";
        return '<div class="journal-row"><span>' + escapeHtml(String(order.side)) + ' ' + escapeHtml(String(order.symbol)) + ' · ' + escapeHtml(String(order.quantity)) + '</span><strong>' + escapeHtml(String(order.status)) + '</strong>' + cancel + '</div>' + error;
      });
      const fillRows = fills.slice(0,8).map((fill:any) => '<div class="journal-fill"><span>' + escapeHtml(String(fill.side)) + ' ' + escapeHtml(String(fill.quantity)) + ' @ ' + escapeHtml(String(fill.price)) + '</span><span>fee ' + escapeHtml(String(fill.fee)) + ' ' + escapeHtml(String(fill.fee_currency)) + '</span></div>');
      journalRoot.innerHTML = orderRows.concat(fillRows).join("") || "No Demo trades yet.";
      journalRoot.querySelectorAll<HTMLButtonElement>("[data-cancel]").forEach(button => button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          const response = await fetch("/api/bot/orders/" + encodeURIComponent(button.dataset.cancel ?? "") + "/cancel",{method:"POST",credentials:"same-origin"});
          const result = await response.json() as {error?:string};
          if (!response.ok) notice.textContent = result.error ?? "Could not cancel order.";
          await loadBotData();
        } catch { notice.textContent = "Could not reach the Demo execution service."; }
      }));
    } catch { /* Journal refresh is best-effort; status remains authoritative. */ }
  }
  startButton.addEventListener("click",async()=>{
    startButton.disabled=true;
    notice.textContent="Starting the Bybit Demo strategy…";
    try {
      const response=await fetch("/api/bot/start",{method:"POST",credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"application/json",Accept:"application/json"},body:JSON.stringify({symbol:symbolInput.value,order_notional_usdt:budgetInput.value})});
      const result=await response.json() as {error?:string};
      if(!response.ok) throw new Error(result.error ?? "bot_start_failed");
      notice.textContent="Demo strategy started. The engine waits for a closed-candle SMA signal; no simulated fills are used.";
      await checkStatus(); await loadBotData();
    } catch(error) {
      const reason=error instanceof Error?error.message:"Could not start Demo strategy.";
      notice.textContent=reason === "demo_external_base_balance" ? "This market already has base-coin funds outside the bot ledger. Choose a symbol with zero base-coin balance or clear that Demo balance first; the bot will not mix manual and bot-owned assets." : reason === "demo_base_inventory_shortfall" ? "The exchange base-coin balance is below the bot ledger. Trading remains blocked; reconcile the exchange state and managed position before restarting." : reason;
      startButton.disabled=false;
    }
  });
  stopButton.addEventListener("click",async()=>{
    stopButton.disabled=true;
    notice.textContent="Stopping the Demo strategy and cancelling its managed open orders…";
    try {
      const response=await fetch("/api/bot/stop",{method:"POST",credentials:"same-origin",cache:"no-store"});
      const result=await response.json() as {error?:string;reconciliation_hold?:boolean};
      if(!response.ok) throw new Error(result.error ?? "bot_stop_failed");
      notice.textContent=result.reconciliation_hold?"Stopped with a safety hold; reconcile managed orders before restarting.":"Demo strategy stopped. Pending entry orders were cancelled; protective OCO exits remain active for existing positions.";
      await checkStatus(); await loadBotData();
    } catch(error) {
      notice.textContent=error instanceof Error?error.message:"Could not stop Demo strategy.";
      stopButton.disabled=false;
    }
  });
  reconcileButton.addEventListener("click",async()=>{
    reconcileButton.disabled=true;
    notice.textContent="Checking Bybit order history, executions and managed inventory…";
    try {
      const response=await fetch("/api/bot/reconcile",{method:"POST",credentials:"same-origin",cache:"no-store"});
      const result=await response.json() as {error?:string;reconciliation_hold?:boolean};
      if(!response.ok) throw new Error(result.error ?? "reconciliation_failed");
      notice.textContent=result.reconciliation_hold?"Safety hold remains. The exchange state still needs manual review.":"Exchange reconciliation completed. The bot remains stopped; press Start Demo when ready.";
      await checkStatus(); await loadBotData();
    } catch(error) {
      notice.textContent=error instanceof Error?error.message:"Could not reconcile Demo orders.";
      reconcileButton.disabled=false;
    }
  });
  connectButton.addEventListener("click",()=>{demoForm.hidden=!demoForm.hidden;connectButton.textContent=demoForm.hidden?"Show connection form":"Hide connection form";});
  demoForm.addEventListener("submit",async event=>{
    event.preventDefault();
    demoSubmit.disabled=true; demoSubmit.textContent="Verifying";
    const apiKey=(document.querySelector<HTMLInputElement>("#demo-api-key")!).value;
    const apiSecret=(document.querySelector<HTMLInputElement>("#demo-api-secret")!).value;
    try {
      const response=await fetch("/api/demo/connect",{method:"POST",credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"application/json",Accept:"application/json"},body:JSON.stringify({apiKey,apiSecret})});
      const result=await response.json() as {error?:string;account?:{totalEquity?:string};permissions?:{spotTrade:boolean|null;contractTrade:boolean|null;verified:boolean}};
      if(!response.ok) throw new Error(result.error ?? "connection_failed");
      (document.querySelector<HTMLInputElement>("#demo-api-key")!).value="";
      (document.querySelector<HTMLInputElement>("#demo-api-secret")!).value="";
      demoForm.hidden=true;
      demoConnectError = "";
      notice.textContent=result.permissions?.verified
        ? "Bybit Demo key verified. Read access and the reported trade permissions are confirmed. The trading engine is not connected yet; no orders have been placed."
        : "Bybit Demo account access verified. This Demo API did not expose API-key permission metadata; confirm Read and Spot Trade are enabled in Bybit Demo key settings. Bybit will enforce trade permission on any order request. No orders have been placed.";
      await checkStatus(); await loadDemoAccount(true);
    } catch(error) {
      const reason=error instanceof Error?error.message:"connection_failed";
      demoConnectError = reason.startsWith("Stop and reconcile the Demo bot") ? "Credential changes are blocked while a position, order or OCO bracket is active. " + reason
        : reason === "demo_credentials_encryption_not_configured" ? "Demo credential encryption is not configured on the server."
        : reason === "demo_credentials_encryption_key_encoding_invalid" ? "The server-side Demo credential encryption key has an invalid format. This is a site configuration problem, not an error in your Bybit API key."
        : reason === "demo_credentials_encryption_key_length_invalid" ? "The server-side Demo credential encryption key must decode to exactly 32 bytes. This is a site configuration problem; your Bybit API key is not the cause."
        : reason === "bybit_api_key_read_only" ? "This key is read-only. Create a Bybit Demo key with read and trade permissions."
        : reason === "bybit_api_spot_trade_permission_missing" ? "This website currently trades Bybit Demo Spot only. Enable Spot Trade on the Demo API key; Derivatives-only permission is not sufficient."
        : reason === "bybit_api_trade_permission_missing" ? "This key has no Spot or Derivatives order permission. Enable only the required Demo trading permission."
        : reason === "bybit_rejected_credentials_or_permissions" ? "Bybit rejected the Demo key or it lacks account-read permissions. Confirm this is a Bybit Demo key, not a Live key."
        : reason === "bybit_http_403" ? "Bybit Demo refused the request from the Cloudflare server (HTTP 403). This is a network or regional access block, not proof that your API key is wrong."
        : reason === "bybit_http_404" ? "The configured Global Demo API endpoint returned 404. This build uses api-demo.bybit.com and does not support the separate Bybit EU API environment."
        : reason === "bybit_http_451" ? "Bybit Demo is unavailable to this server location (HTTP 451). The app cannot complete the connection from the current region."
        : reason === "bybit_http_429" ? "Bybit Demo rate-limited the connection attempt. Wait briefly and try again."
        : reason.startsWith("bybit_http_5") ? "Bybit Demo is temporarily returning a server error. Try again later."
        : reason === "bybit_network_timeout" ? "The request to Bybit Demo timed out. The server could not reach the Demo API in time."
        : reason === "bybit_network_unreachable" ? "The Cloudflare server could not reach the Bybit Demo API."
        : reason === "bybit_api_10003" ? "Bybit rejected this key at the Global Demo endpoint. Make sure it was created in Bybit Global Demo on bybit.com, not Live, Testnet, or Bybit EU."
        : reason === "bybit_api_10004" ? "Bybit rejected the API signature. Check that the API Secret belongs to this exact Demo API Key and that it is an HMAC key (RSA keys are not supported)."
        : reason === "bybit_api_10005" ? "Bybit denied the API permissions. Enable account read access and the required Demo Spot trade permission."
        : reason === "bybit_api_10010" ? "Bybit rejected the request because the Worker server IP is not on this key's IP allowlist. Your home/computer IP is not the Worker egress IP; this deployment has no dedicated static egress IP configured."
        : reason === "bybit_api_10024" ? "Bybit blocked this API request at its compliance/regional-access layer (10024). This is not a bad-secret error; confirm that Demo API access is available for your Bybit account and region with Bybit support."
        : reason.startsWith("bybit_api_") ? "Bybit rejected the request (code " + reason.slice("bybit_api_".length) + "). Check the Demo key, permissions, and API restrictions."
        : reason === "demo_connection_failed" ? "The server could not complete the Bybit Demo connection; no more specific diagnostic was returned."
        : "Bybit Demo connection failed: " + reason;
      notice.textContent = demoConnectError;
    } finally { demoSubmit.disabled=false; demoSubmit.textContent="Verify and connect"; }
  });
  document.querySelector<HTMLButtonElement>("#demo-disconnect")!.addEventListener("click",async()=>{
    try {
      const response = await fetch("/api/demo/disconnect",{method:"POST",credentials:"same-origin"});
      const result = await response.json() as {error?:string};
      if (!response.ok) throw new Error(result.error ?? "disconnect_failed");
      accountPanel.hidden=true; notice.textContent="Bybit Demo credentials removed."; await checkStatus();
    } catch(error) {
      notice.textContent = error instanceof Error ? error.message : "Could not disconnect the Demo account.";
    }
  });
  if (document.querySelector<HTMLElement>("#exchange-status")!.textContent==="Connected · Demo") void loadDemoAccount();
  const timer = window.setInterval(() => { void checkStatus(); }, 30000);
  const onVisibility = () => { if (document.visibilityState === "visible") void checkStatus(); };
  document.addEventListener("visibilitychange", onVisibility);

  document.querySelector<HTMLButtonElement>("#logout")!.addEventListener("click", async () => {
    disposed = true;
    window.clearInterval(timer);
    document.removeEventListener("visibilitychange", onVisibility);
    try {
      await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
    } finally {
      renderLogin();
    }
  });
  void checkStatus();
}

function renderLogin(message = "") {
  root!.innerHTML = `
    <main class="app login">
      <div class="brand">AUTONOMOUS TRADING BOT</div>
      <form id="login-form">
        <label for="password">PASSWORD</label>
        <input id="password" name="password" type="password" autocomplete="current-password" maxlength="512" required autofocus>
        <p id="login-error" role="alert">${escapeHtml(message)}</p>
        <button class="primary" id="login-submit" type="submit">Sign in</button>
      </form>
    </main>`;
  const form = document.querySelector<HTMLFormElement>("#login-form")!;
  const input = document.querySelector<HTMLInputElement>("#password")!;
  const button = document.querySelector<HTMLButtonElement>("#login-submit")!;
  const error = document.querySelector<HTMLElement>("#login-error")!;
  form.addEventListener("submit", async event => {
    event.preventDefault();
    button.disabled = true;
    button.textContent = "Checking";
    error.textContent = "";
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ password: input.value })
      });
      const result = await response.json() as { retry_after?: number };
      if (response.ok) {
        input.value = "";
        await boot();
        return;
      }
      if (response.status === 429) {
        error.textContent = "Too many attempts. Try again in " +
          Math.max(1, Math.ceil((result.retry_after ?? 900) / 60)) + " minute(s).";
      } else if (response.status === 503) {
        error.textContent = "Authentication is not configured.";
      } else {
        error.textContent = "Incorrect password.";
      }
    } catch {
      error.textContent = "Authentication service is unavailable.";
    } finally {
      button.disabled = false;
      button.textContent = "Sign in";
      input.focus();
    }
  });
  input.focus();
}

async function boot() {
  try {
    const response = await fetch("/api/session", {
      credentials: "same-origin", cache: "no-store",
      headers: { Accept: "application/json" }
    });
    if (response.status === 401) return renderLogin();
    if (response.status === 503) return renderLogin("Authentication is not configured.");
    if (!response.ok) throw new Error("Gateway unavailable");
    const session = await response.json() as Session;
    if (!session.authenticated || !session.email) throw new Error("Invalid session");
    renderWorkspace(session.email);
  } catch {
    root!.innerHTML = `
      <main class="app failure">
        <div class="brand">AUTONOMOUS TRADING BOT</div>
        <p>Gateway unavailable</p>
        <button class="primary" id="retry" type="button">Retry</button>
      </main>`;
    document.querySelector<HTMLButtonElement>("#retry")!.addEventListener("click", () => void boot());
  }
}

if ("serviceWorker" in navigator) {
  addEventListener("load", () => {
    void navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => undefined);
  });
}
void boot();
