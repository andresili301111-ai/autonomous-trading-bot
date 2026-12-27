import "./styles.css";

type Session = { authenticated: true; email: string };
type Health = {
  status?: string;
  trading_engine?: string;
  execution?: string;
  demo_exchange?: string;
  demo_trading?: boolean;
};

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
          <input id="budget" type="number" min="0" step="0.01" inputmode="decimal" placeholder="Enter demo budget" disabled>
        </div>
        <p class="notice" id="notice">Demo exchange connection is not configured. No orders can be placed.</p>
        <div class="controls">
          <button class="primary" id="connect" type="button" disabled>Connect demo account</button>
          <div class="secondary-controls">
            <button id="start" type="button" disabled>Start</button>
            <button id="stop" type="button" disabled>Stop</button>
          </div>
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
  let polling = false;
  let disposed = false;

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
      const engineReady = health.trading_engine === "connected";
      const demoReady = health.demo_exchange === "connected" && health.demo_trading === true;
      const running = health.execution === "running";
      botStatus.textContent = running ? "Running" : "Stopped";
      dot.classList.toggle("online", running);
      exchangeStatus.textContent = demoReady ? "Connected · Demo" : "Not connected";
      engineStatus.textContent = engineReady ? "Ready" : "Unavailable";
      executionStatus.textContent = running ? "Running" : "Stopped";
      notice.textContent = demoReady && engineReady
        ? "Demo connection ready. Live trading is not available in this interface."
        : "Demo exchange connection is not configured. No orders can be placed.";
      updated.textContent = new Intl.DateTimeFormat(undefined, {
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).format(new Date());
    } catch {
      botStatus.textContent = "Status unavailable";
      dot.classList.remove("online");
      exchangeStatus.textContent = "Unknown";
      engineStatus.textContent = "Unknown";
      executionStatus.textContent = "Unknown";
      notice.textContent = "Cannot reach the service. Trading controls remain locked.";
      updated.textContent = "—";
    } finally {
      polling = false;
    }
  }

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
