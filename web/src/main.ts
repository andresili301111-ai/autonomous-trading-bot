import "./styles.css";

type Session = { authenticated: true; email: string };
type Health = { status?: string; trading_engine?: string; execution?: string };

const root = document.querySelector<HTMLDivElement>("#app");
if (!root) throw new Error("Missing application root");

const escapeHtml = (value: string) => value.replace(/[&<>"']/g, character =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[character] ?? character)
);

function renderWorkspace(email: string) {
  root!.innerHTML = `
    <main class="workspace">
      <header class="masthead">
        <a class="wordmark" href="/" aria-label="autonomous-trading-bot home">AT<span>/</span>B</a>
        <div class="masthead-meta">
          <span class="product-name">autonomous-trading-bot</span>
          <span class="account">
            <span class="account-email">${escapeHtml(email)}</span>
            <span class="meta-divider" aria-hidden="true"></span>
            <button id="logout" class="text-button" type="button">Sign out</button>
          </span>
        </div>
      </header>

      <section class="overview" aria-labelledby="page-title">
        <div class="section-kicker"><span class="kicker-line"></span> PRIVATE INSTANCE</div>
        <div class="heading-row">
          <div>
            <h1 id="page-title">System status</h1>
            <p class="intro">Current state of the trading environment.</p>
          </div>
          <div class="system-index" aria-hidden="true">SYS <span>—</span> 01</div>
        </div>

        <div class="status-panel" aria-live="polite">
          <div class="panel-heading">
            <span>COMPONENT</span>
            <span>STATE</span>
          </div>
          <div class="status-row" data-component="gateway">
            <div class="component">
              <span class="component-index">01</span>
              <span class="component-name">Gateway</span>
            </div>
            <div class="state">
              <span class="state-mark" aria-hidden="true"></span>
              <strong id="gateway">Checking</strong>
            </div>
          </div>
          <div class="status-row" data-component="engine">
            <div class="component">
              <span class="component-index">02</span>
              <span class="component-name">Trading engine</span>
            </div>
            <div class="state">
              <span class="state-mark" aria-hidden="true"></span>
              <strong id="engine">Checking</strong>
            </div>
          </div>
          <div class="status-row" data-component="execution">
            <div class="component">
              <span class="component-index">03</span>
              <span class="component-name">Order execution</span>
            </div>
            <div class="state">
              <span class="state-mark" aria-hidden="true"></span>
              <strong id="execution">Checking</strong>
            </div>
          </div>
        </div>

        <div class="panel-controls">
          <div class="last-check">
            <span class="last-check-label">LAST CHECK</span>
            <time id="updated">—</time>
          </div>
          <button id="refresh" class="refresh-button" type="button">
            <span class="refresh-symbol" aria-hidden="true">↻</span>
            <span>Refresh status</span>
          </button>
        </div>
      </section>

      <div class="bottom-rule"><span>ATB</span><span>PRIVATE WORKSPACE</span></div>
    </main>`;

  const gateway = document.querySelector<HTMLElement>("#gateway")!;
  const engine = document.querySelector<HTMLElement>("#engine")!;
  const execution = document.querySelector<HTMLElement>("#execution")!;
  const updated = document.querySelector<HTMLElement>("#updated")!;
  const refresh = document.querySelector<HTMLButtonElement>("#refresh")!;

  function setState(element: HTMLElement, value: string, state: "online" | "inactive" | "unknown") {
    element.textContent = value;
    element.closest(".status-row")?.setAttribute("data-state", state);
  }

  async function checkStatus() {
    refresh.disabled = true;
    refresh.classList.add("is-loading");
    try {
      const response = await fetch("/api/health", {
        credentials: "same-origin",
        cache: "no-store",
        headers: { Accept: "application/json" }
      });
      if (!response.ok) throw new Error("Health check failed");
      const health = await response.json() as Health;
      setState(gateway, health.status === "gateway_online" ? "Online" : "Unavailable",
        health.status === "gateway_online" ? "online" : "inactive");
      setState(engine, health.trading_engine === "connected" ? "Connected" : "Not connected",
        health.trading_engine === "connected" ? "online" : "inactive");
      setState(execution, health.execution === "enabled" ? "Enabled" : "Disabled",
        health.execution === "enabled" ? "online" : "inactive");
      updated.textContent = new Intl.DateTimeFormat(undefined, {
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).format(new Date());
      updated.setAttribute("datetime", new Date().toISOString());
    } catch {
      setState(gateway, "Unavailable", "unknown");
      setState(engine, "Unknown", "unknown");
      setState(execution, "Unknown", "unknown");
      updated.textContent = "Status unavailable";
      updated.removeAttribute("datetime");
    } finally {
      refresh.disabled = false;
      refresh.classList.remove("is-loading");
    }
  }

  refresh.addEventListener("click", () => void checkStatus());
  document.querySelector<HTMLButtonElement>("#logout")!.addEventListener("click", async () => {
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
    <main class="login-shell">
      <header class="login-brand">
        <span class="wordmark">AT<span>/</span>B</span>
        <span class="product-name">autonomous-trading-bot</span>
      </header>
      <section class="login-content">
        <div class="section-kicker"><span class="kicker-line"></span> PRIVATE INSTANCE</div>
        <h1>Sign in</h1>
        <p class="intro">Enter your workspace password to continue.</p>
        <form id="login-form">
          <label for="password">WORKSPACE PASSWORD</label>
          <input id="password" name="password" type="password" autocomplete="current-password" maxlength="512" required autofocus>
          <p id="login-error" role="alert">${escapeHtml(message)}</p>
          <button id="login-submit" type="submit">Continue <span aria-hidden="true">→</span></button>
        </form>
      </section>
      <div class="bottom-rule"><span>ATB</span><span>PRIVATE WORKSPACE</span></div>
    </main>`;

  const form = document.querySelector<HTMLFormElement>("#login-form")!;
  const input = document.querySelector<HTMLInputElement>("#password")!;
  const button = document.querySelector<HTMLButtonElement>("#login-submit")!;
  const error = document.querySelector<HTMLElement>("#login-error")!;

  form.addEventListener("submit", async event => {
    event.preventDefault();
    button.disabled = true;
    button.textContent = "Checking…";
    error.textContent = "";
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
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
      button.innerHTML = 'Continue <span aria-hidden="true">→</span>';
      input.focus();
    }
  });
  input.focus();
}

async function boot() {
  try {
    const response = await fetch("/api/session", {
      credentials: "same-origin",
      cache: "no-store",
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
      <main class="login-shell failure">
        <header class="login-brand"><span class="wordmark">AT<span>/</span>B</span><span class="product-name">autonomous-trading-bot</span></header>
        <section class="login-content"><h1>Connection unavailable</h1><p class="intro">The gateway could not be reached.</p><button id="retry" class="primary-button" type="button">Try again <span aria-hidden="true">→</span></button></section>
        <div class="bottom-rule"><span>ATB</span><span>PRIVATE WORKSPACE</span></div>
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
