import "./styles.css";
import "./workspace.css";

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
    <div class="app-shell">
      <header class="app-header">
        <a class="brand" href="#overview" aria-label="Autonomous trading workspace">
          <span class="brand-symbol"><i></i><b>A</b></span>
          <span class="brand-name"><strong>AUTONOMOUS</strong><small>TRADING WORKSPACE</small></span>
        </a>
        <nav class="main-nav" aria-label="Workspace sections">
          <a class="nav-item active" href="#overview">Overview</a>
          <a class="nav-item" href="#execution-history">Activity</a>
          <a class="nav-item" href="#execution-controls">Controls</a>
        </nav>
        <div class="header-actions">
          <span class="environment-pill"><i></i> DEMO ENVIRONMENT</span>
          <span class="secure-label"><span class="secure-icon">⌑</span> PRIVATE</span>
          <button class="logout-button" id="logout" type="button" aria-label="Sign out">↗</button>
        </div>
      </header>
      <div class="workspace-grid">
        <aside class="control-column" id="execution-controls">
          <div class="column-caption"><span>WORKSPACE</span><span>01 — 03</span></div>
          <section class="account-card" id="account-data" hidden aria-live="polite">
            <div class="account-card-top"><span class="eyebrow-label">BYBIT / DEMO ACCOUNT</span><span class="sync-state"><i></i> CONNECTED</span></div>
            <div class="equity-label">Total equity</div>
            <strong class="equity-value" id="demo-equity">—</strong>
            <div class="account-divider"></div>
            <div class="account-facts">
              <div><span>Wallet balance</span><strong id="demo-wallet">—</strong></div>
              <div><span>Spot assets</span><strong id="demo-positions">—</strong></div>
              <div><span>Open orders</span><strong id="demo-orders">—</strong></div>
              <div><span>Permissions</span><strong id="demo-permissions">—</strong></div>
            </div>
            <button class="text-action" id="demo-disconnect" type="button">Disconnect account <span>↗</span></button>
          </section>
          <section class="control-card">
            <div class="card-heading"><div><span class="eyebrow-label">02 / EXECUTION</span><h1>Strategy controls</h1></div><span class="demo-tag">SPOT</span></div>
            <div class="field"><label>VENUE</label><div class="venue-value">Bybit Demo <span>· Spot</span></div></div>
            <div class="field"><label for="symbol">MARKET</label><div class="input-shell"><span class="field-prefix">◈</span><input id="symbol" type="text" value="BTCUSDT" minlength="5" maxlength="20" pattern="[A-Z0-9]{5,20}" autocapitalize="characters" spellcheck="false" disabled></div></div>
            <div class="field"><label for="budget">ORDER SIZE <span>USDT</span></label><div class="input-shell"><input id="budget" type="number" min="5" max="25" step="0.01" inputmode="decimal" value="10" placeholder="5–25 USDT" disabled><span class="input-suffix">USDT</span></div></div>
            <div class="execution-note" id="notice" role="status">Demo exchange connection is not configured. No orders can be placed.</div>
            <div class="strategy-actions"><div class="run-actions"><button class="run-button" id="start" type="button" disabled><span class="run-icon">▶</span> Start strategy</button><button class="stop-button" id="stop" type="button" disabled aria-label="Stop strategy">Ⅱ</button></div><button class="reconcile-button" id="test-order" type="button" disabled>Test one Demo order <span>↗</span></button><button class="reconcile-button" id="reconcile" type="button" disabled>Reconcile exchange state <span>↗</span></button></div>
          </section>
          <section class="connection-card">
            <div class="connection-heading"><div><span class="eyebrow-label">01 / EXCHANGE ACCESS</span><h2>Connect account</h2></div><span class="lock-mark">⌑</span></div>
            <button class="connection-toggle" id="connect" type="button">Hide connection form <span>−</span></button>
            <form id="demo-form" class="demo-form">
              <label for="demo-api-key">API KEY</label><input id="demo-api-key" name="apiKey" type="password" autocomplete="off" required maxlength="256" placeholder="Enter Demo API key">
              <label for="demo-api-secret">API SECRET</label><input id="demo-api-secret" name="apiSecret" type="password" autocomplete="off" required maxlength="256" placeholder="Enter Demo API secret">
              <p class="form-note">Use a Bybit Global Demo key with account read and Spot Trade permissions. No transfer or withdrawal access. Credentials are encrypted before storage.</p>
              <button class="verify-button" id="demo-submit" type="submit">Verify &amp; connect <span>↗</span></button>
            </form>
          </section>
          <section class="service-card">
            <div class="service-heading"><span class="eyebrow-label">SYSTEM STATUS</span><span class="service-live">3 checks</span></div>
            <div class="service-row"><span>Exchange</span><strong id="exchange-status">Not connected</strong></div>
            <div class="service-row"><span>Trading engine</span><strong id="engine-status">Unavailable</strong></div>
            <div class="service-row"><span>Execution</span><strong id="execution-status">Disabled</strong></div>
          </section>
        </aside>
        <main class="main-column" id="overview">
          <section class="page-intro">
            <div class="intro-copy"><div class="breadcrumb"><span>PRIVATE WORKSPACE</span><i>/</i><b>OVERVIEW</b></div><div class="intro-title-row"><h2>Trading overview</h2><span class="live-clock"><i></i> UPDATED <b id="updated">—</b></span></div><p>One view of your strategy, account exposure and execution state.</p></div>
            <div class="strategy-identity"><span class="strategy-emblem">S<span>↗</span></span><div><small>STRATEGY MODEL</small><strong>SMA <i>5 / 20</i></strong></div></div>
          </section>
          <section class="status-banner">
            <div class="status-indicator"><i class="dot" id="status-dot"></i><div><small>STRATEGY STATUS</small><strong id="bot-status" aria-live="polite">Checking status</strong></div></div>
            <div class="banner-divider"></div><div class="banner-detail"><small>CONFIGURED VENUE</small><strong>BYBIT <i>DEMO SPOT</i></strong></div><div class="banner-detail"><small>RISK LIMIT</small><strong>25 USDT <i>/ ORDER</i></strong></div><div class="banner-end"><span>PRIVATE INSTANCE</span><b>TEST MODE</b></div>
          </section>
          <section class="overview-empty" aria-live="polite">
            <div class="empty-copy"><span class="eyebrow-label">AWAITING VERIFIED DATA</span><h3>Your trading workspace,<br><em>ready when you are.</em></h3><p>Connect the Bybit Demo account and confirm the trading engine. Verified balances, performance and order activity will populate this view automatically.</p><div class="empty-tags"><span><i></i> NO MOCK DATA</span><span>DEMO ONLY</span><span>LIVE ROUTING DISABLED</span></div></div>
          </section>
          <section class="trading-data" id="trading-data" hidden aria-live="polite">
            <div class="performance-header"><div><span class="eyebrow-label">01 / PERFORMANCE</span><h3>Strategy performance</h3></div><span class="verified-source"><i></i> VERIFIED ENGINE DATA</span></div>
            <div class="performance-layout">
              <article class="pnl-feature"><div class="pnl-feature-top"><span>NET PROFIT &amp; LOSS</span><span class="pnl-period">ALL TIME</span></div><strong id="total-pnl">—</strong><div class="pnl-feature-bottom"><span>Realized + unrealized</span><span class="pnl-unit">USDT</span></div></article>
              <div class="performance-stats"><article class="stat-tile"><span>Realized PnL</span><strong id="realized-pnl">—</strong><small>Closed positions</small></article><article class="stat-tile"><span>Unrealized PnL</span><strong id="unrealized-pnl">—</strong><small>Open exposure</small></article><article class="stat-tile"><span>Bot position</span><strong id="bot-position">—</strong><small>Managed base quantity</small></article><article class="stat-tile"><span>Trading fees</span><strong id="trading-fees">—</strong><small>Recorded by currency</small></article></div>
            </div>
            <div class="integrity-line"><span>ACCOUNTING INTEGRITY</span><strong id="pnl-quality">—</strong><i></i><span>Bot ledger completeness</span></div>
            <section class="journal-panel" id="execution-history"><div class="journal-heading"><div><span class="eyebrow-label">02 / ORDER LIFECYCLE</span><h3>Recent activity</h3></div><span class="journal-live">ORDER JOURNAL</span></div><div class="journal-columns"><span>ORDER / FILL</span><span>STATUS / DETAILS</span><span>ACTION</span></div><div id="trade-journal" class="trade-journal">No Demo trades yet.</div></section>
          </section>
          <footer class="page-footer"><span>${escapeHtml(email)}</span><span>PRIVATE INSTANCE <i>·</i> DEMO ENVIRONMENT</span></footer>
        </main>
      </div>
    </div>`;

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
  const testOrderButton = document.querySelector<HTMLButtonElement>("#test-order")!;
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
      testOrderButton.disabled = !demoReady || !engineReady || !running || botHold || health.bot_status === "degraded";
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
      testOrderButton.disabled = true;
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
      const strategyReason = typeof state.account?.strategy_reason === "string" ? state.account.strategy_reason : "";
      document.querySelector<HTMLElement>("#realized-pnl")!.textContent = trading.realized_pnl_quote == null ? "—" : String(trading.realized_pnl_quote) + " USDT";
      document.querySelector<HTMLElement>("#unrealized-pnl")!.textContent = trading.unrealized_pnl_quote == null ? "—" : String(trading.unrealized_pnl_quote) + " USDT";
      document.querySelector<HTMLElement>("#total-pnl")!.textContent = trading.total_pnl_quote == null ? "—" : String(trading.total_pnl_quote) + " USDT";
      document.querySelector<HTMLElement>("#bot-position")!.textContent = trading.position_qty == null ? "—" : String(trading.position_qty);
      document.querySelector<HTMLElement>("#trading-fees")!.textContent = Object.entries(trading.fees_by_currency ?? {}).map(([currency,amount]) => String(amount) + " " + currency).join(" / ") || "—";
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
      const hasActiveOrder = orders.some((order:any) => ["submitting","unknown","accepted","open","partially_filled","cancel_requested"].includes(String(order.status)));
      if (state.status === "running" && !state.reconciliation_hold && strategyReason && !hasActiveOrder) {
        notice.textContent = "Demo strategy is running; no entry on the latest tick: " + strategyReason;
      }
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
  testOrderButton.addEventListener("click",async()=>{
    const symbol = symbolInput.value.trim().toUpperCase();
    const budget = budgetInput.value;
    const confirmed = window.confirm(
      "Submit ONE real Bybit Demo Spot test entry?\n\n" +
      "Market: " + symbol + "\n" +
      "Maximum configured budget: " + budget + " USDT (hard cap 25 USDT)\n" +
      "Order: marketable Limit IOC Buy\n" +
      "Attached exits: 2% stop-loss / 4% take-profit\n\n" +
      "This bypasses only the SMA crossover condition. All balance, market, exposure and order-size checks remain active. The order may be accepted but not filled."
    );
    if (!confirmed) return;
    testOrderButton.disabled = true;
    notice.textContent = "Queueing one explicitly confirmed Bybit Demo test entry…";
    let queuedMessage = "";
    try {
      const response = await fetch("/api/bot/test-order",{
        method:"POST",credentials:"same-origin",cache:"no-store",
        headers:{"Content-Type":"application/json",Accept:"application/json"},body:"{}"
      });
      const result = await response.json() as {error?:string;queued?:boolean;symbol?:string;order_notional_usdt?:string};
      if (!response.ok) throw new Error(result.error ?? "demo_test_order_failed");
      queuedMessage = "One Demo test entry queued for " + String(result.symbol ?? symbol) +
        " (configured cap " + String(result.order_notional_usdt ?? budget) +
        " USDT). It will pass the normal risk gates on the next engine tick. Check Order Lifecycle for accepted/rejected/filled status.";
      await checkStatus();
      await loadBotData();
      notice.textContent = queuedMessage;
    } catch(error) {
      notice.textContent = error instanceof Error ? error.message : "Could not queue the Demo test order.";
      await checkStatus();
    }
  });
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
        : reason.startsWith("bybit_http_403") ? (reason.includes("Amazon CloudFront distribution is configured to block access from your country") ? "Bybit Global Demo blocked the Cloudflare server at its country-access filter. This is not an API-key error. The app will not route around regional restrictions. Bybit EU uses a separate API environment; its Demo API compatibility must be confirmed by Bybit before switching. Details: " : "Bybit Demo refused the request (HTTP 403). Exchange diagnostics: ") + (reason.includes(": ") ? reason.slice(reason.indexOf(": ") + 2) : "No additional diagnostics returned.")
        : reason.startsWith("bybit_http_404") ? "The configured Global Demo API endpoint returned 404. This build uses api-demo.bybit.com and does not support the separate Bybit EU API environment."
        : reason.startsWith("bybit_http_451") ? "Bybit Demo is unavailable to this server location (HTTP 451). The app cannot complete the connection from the current region."
        : reason.startsWith("bybit_http_429") ? "Bybit Demo rate-limited the connection attempt. Wait briefly and try again."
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
