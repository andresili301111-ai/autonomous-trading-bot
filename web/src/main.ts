import "./styles.css";

type Session = { authenticated: true; email: string };
type Health = {
  status?: string;
  trading_engine?: string;
  execution?: string;
  demo_exchange?: string;
  demo_trading?: boolean;
  bot_status?: string;
  reconciliation_hold?: boolean;
};
type DemoAccount = { connected?: boolean; permissions?: {spotTrade:boolean;contractTrade:boolean}; account?: { totalEquity?: string; totalWalletBalance?: string; coins?: {coin:string;walletBalance:string}[] }; positions?: {symbol:string;side:string;size:string;unrealisedPnl:string}[]; openOrders?: {symbol:string;side:string;orderType:string;qty:string;price:string;orderStatus:string}[]; error?: string };

const root = document.querySelector<HTMLDivElement>("#app");
if (!root) throw new Error("Missing application root");

const escapeHtml = (value: string) => value.replace(/[&<>"']/g, character =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[character] ?? character)
);

function renderWorkspace(email: string) {
  root!.innerHTML = `
    <main class="app">
      <header class="header">
        <span class="brand">AUTONOMOUS TRADING BOT</span>
        <button class="quiet" id="logout" type="button">Sign out</button>
      </header>
      <section class="workspace" aria-label="Trading bot controls">
        <div class="mode">DEMO ACCOUNT</div>
        <div class="status-line">
          <span class="dot" id="status-dot"></span>
          <strong id="bot-status" aria-live="polite">Checking status</strong>
        </div>
        <div class="field">
          <label for="exchange">EXCHANGE</label>
          <select id="exchange" disabled>
            <option value="bybit-demo">Bybit Demo</option>
            <option value="binance-testnet">Binance Testnet</option>
            <option value="okx-demo">OKX Demo Trading</option>
          </select>
        </div>
        <div class="field">
          <label for="budget">BUDGET (USDT)</label>
          <input id="budget" type="number" min="5" max="25" step="0.01" inputmode="decimal" value="10" placeholder="5–25 USDT" disabled>
        </div>
        <p class="notice" id="notice">Demo exchange connection is not configured. No orders can be placed.</p>
        <div class="controls">
          <button class="primary" id="connect" type="button">Connect demo account</button>
          <form id="demo-form" class="demo-form" hidden>
            <label for="demo-api-key">BYBIT DEMO API KEY</label>
            <input id="demo-api-key" name="apiKey" type="password" autocomplete="off" required maxlength="256">
            <label for="demo-api-secret">BYBIT DEMO API SECRET</label>
            <input id="demo-api-secret" name="apiSecret" type="password" autocomplete="off" required maxlength="256">
            <p class="form-note">Use only a Bybit Demo key. This app calls Demo account and trading endpoints only; it never calls transfer or withdrawal endpoints. The key is encrypted before storage and never shown again.</p>
            <button class="primary" id="demo-submit" type="submit">Verify and connect</button>
          </form>
          <section class="account-data" id="account-data" hidden aria-live="polite">
            <div><span>Demo equity</span><strong id="demo-equity">—</strong></div>
            <div><span>Wallet balance</span><strong id="demo-wallet">—</strong></div>
            <div><span>Open positions</span><strong id="demo-positions">—</strong></div>
            <div><span>Open orders</span><strong id="demo-orders">—</strong></div>
            <div><span>Trade permissions</span><strong id="demo-permissions">—</strong></div>
            <button class="quiet disconnect" id="demo-disconnect" type="button">Disconnect demo account</button>
          </section>
          <div class="secondary-controls">
            <button id="start" type="button" disabled>Start Demo</button>
            <button id="stop" type="button" disabled>Stop</button>
          </div>
          <section class="trading-data" id="trading-data" hidden aria-live="polite">
            <div class="trading-heading">STRATEGY / SMA 5–20 / SPOT</div>
            <div class="trading-metrics">
              <div><span>Realized PnL</span><strong id="realized-pnl">—</strong></div>
              <div><span>Unrealized PnL</span><strong id="unrealized-pnl">—</strong></div>
              <div><span>Net PnL</span><strong id="total-pnl">—</strong></div>
              <div><span>Bot position</span><strong id="bot-position">—</strong></div>
              <div><span>Trading fees</span><strong id="trading-fees">—</strong></div>
              <div><span>Accounting</span><strong id="pnl-quality">—</strong></div>
            </div>
            <div class="journal-heading">RECENT ORDERS / FILLS</div>
            <div id="trade-journal" class="trade-journal">No Demo trades yet.</div>
          </section>
        </div>
        <div class="details">
          <div><span>Exchange</span><strong id="exchange-status">Not connected</strong></div>
          <div><span>Trading engine</span><strong id="engine-status">Unavailable</strong></div>
          <div><span>Execution</span><strong id="execution-status">Disabled</strong></div>
        </div>
      </section>
      <footer><span>${escapeHtml(email)}</span><span id="updated">—</span></footer>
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
  const budgetInput = document.querySelector<HTMLInputElement>("#budget")!;
  const symbolInput = document.querySelector<HTMLInputElement>("#symbol")!;
  const tradingPanel = document.querySelector<HTMLElement>("#trading-data")!;
  let demoReady = false;
  let engineReady = false;
  let botHold = false;
  let polling = false;
  let disposed = false;
  let accountLoaded = false;
  let accountLoading = false;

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
      connectButton.textContent = demoReady ? "Demo account connected" : "Connect demo account";
      accountPanel.hidden = !demoReady;
      botStatus.textContent = running ? "Running" : "Stopped";
      dot.classList.toggle("online", running);
      exchangeStatus.textContent = demoReady ? "Connected · Demo" : "Not connected";
      engineStatus.textContent = engineReady ? "Ready" : "Unavailable";
      executionStatus.textContent = running ? "Running" : "Stopped";
      notice.textContent = botHold
        ? "SAFETY HOLD: an order or account state needs reconciliation. Restart is disabled."
        : running
          ? "Bybit Demo strategy is running. Spot only; max 25 USDT per order; 2% attached stop-loss on entries."
          : demoReady && engineReady
            ? "Bybit Demo and Python SMA engine are ready. Start runs a real Demo Spot strategy; no live endpoints are used."
            : demoReady
              ? "Bybit Demo connected. Waiting for the Python strategy engine."
              : "Demo exchange connection is not configured. No orders can be placed."; 
      tradingPanel.hidden = !demoReady || !engineReady;
      if (demoReady && engineReady) void loadBotData();
      updated.textContent = new Intl.DateTimeFormat(undefined, {
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).format(new Date());
      if (demoReady && !accountLoaded) void loadDemoAccount();
    } catch {
      botStatus.textContent = "Status unavailable";
      dot.classList.remove("online");
      exchangeStatus.textContent = "Unknown";
      engineStatus.textContent = "Unknown";
      executionStatus.textContent = "Stopped";
      startButton.disabled = true;
      stopButton.disabled = true;
      connectButton.disabled = false;
      accountPanel.hidden = true;
      notice.textContent = "Cannot reach the service. Trading controls remain locked.";
      updated.textContent = "—";
    } finally {
      polling = false;
    }
  }

  async function loadDemoAccount() {
    if (accountLoaded || accountLoading) return;
    accountLoading = true;
    try {
      const response = await fetch("/api/demo/account",{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}});
      if (!response.ok) throw new Error("account_unavailable");
      const data = await response.json() as DemoAccount;
      if (!data.connected || !data.account) return;
      document.querySelector<HTMLElement>("#demo-equity")!.textContent = data.account.totalEquity ?? "—";
      document.querySelector<HTMLElement>("#demo-wallet")!.textContent = data.account.totalWalletBalance ?? "—";
      document.querySelector<HTMLElement>("#demo-positions")!.textContent = String(data.positions?.length ?? 0);
      document.querySelector<HTMLElement>("#demo-orders")!.textContent = String(data.openOrders?.length ?? 0);
      document.querySelector<HTMLElement>("#demo-permissions")!.textContent = [data.permissions?.spotTrade ? "Spot" : "", data.permissions?.contractTrade ? "Derivatives" : ""].filter(Boolean).join(" + ") || "None";
      accountPanel.hidden = false;
      accountLoaded = true;
    } catch { accountLoaded = false; notice.textContent = "Demo account connected, but account details could not be refreshed."; }
    finally { accountLoading = false; }
  }
  connectButton.addEventListener("click",()=>{demoForm.hidden=!demoForm.hidden;});
  demoForm.addEventListener("submit",async event=>{
    event.preventDefault();
    demoSubmit.disabled=true; demoSubmit.textContent="Verifying";
    const apiKey=(document.querySelector<HTMLInputElement>("#demo-api-key")!).value;
    const apiSecret=(document.querySelector<HTMLInputElement>("#demo-api-secret")!).value;
    try {
      const response=await fetch("/api/demo/connect",{method:"POST",credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"application/json",Accept:"application/json"},body:JSON.stringify({apiKey,apiSecret})});
      const result=await response.json() as {error?:string;account?:{totalEquity?:string};permissions?:{spotTrade:boolean;contractTrade:boolean}};
      if(!response.ok) throw new Error(result.error ?? "connection_failed");
      (document.querySelector<HTMLInputElement>("#demo-api-key")!).value="";
      (document.querySelector<HTMLInputElement>("#demo-api-secret")!).value="";
      demoForm.hidden=true;
      notice.textContent="Bybit Demo key verified. Read access and the reported trade permissions are confirmed. The trading engine is not connected yet; no orders have been placed.";
      await checkStatus(); await loadDemoAccount();
    } catch(error) {
      const reason=error instanceof Error?error.message:"connection_failed";
      notice.textContent=reason==="demo_credentials_encryption_not_configured"?"Demo credential encryption is not configured on the server.":reason==="bybit_api_key_read_only"?"This key is read-only. Create a Demo key with read and trade permissions.":reason==="bybit_api_trade_permission_missing"?"No Spot or Derivatives order permission was found on this key.":reason==="bybit_rejected_credentials_or_permissions"?"Bybit rejected the Demo key or it lacks account-read permissions.":"Could not connect to Bybit Demo. Check the key, permissions and exchange availability.";
    } finally { demoSubmit.disabled=false; demoSubmit.textContent="Verify and connect"; }
  });
  document.querySelector<HTMLButtonElement>("#demo-disconnect")!.addEventListener("click",async()=>{
    try { await fetch("/api/demo/disconnect",{method:"POST",credentials:"same-origin"}); accountPanel.hidden=true; notice.textContent="Bybit Demo credentials removed."; await checkStatus(); }
    catch { notice.textContent="Could not disconnect the Demo account."; }
  });
  if (document.querySelector<HTMLElement>("#exchange-status")!.textContent==="Connected · Demo") void loadDemoAccount();
  const timer = window.setInterval(() => void checkStatus(), 15000);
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
