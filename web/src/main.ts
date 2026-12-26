import "./styles.css";

type Session = { authenticated: true; email: string };
type Health = {
  status?: string;
  trading_engine?: string;
  execution?: string;
};

const root = document.querySelector<HTMLDivElement>("#app");
if (!root) throw new Error("Missing application root");

const safe = (value: string) =>
  value.replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] ?? c)
  );

function renderWorkspace(email: string) {
  root!.innerHTML = `
    <main class="workspace">
      <header class="topline">
        <a class="wordmark" href="/" aria-label="autonomous-trading-bot">ATB<span>/</span></a>
        <div class="session">
          <span class="session-state"><i></i> AUTHENTICATED</span>
          <span class="session-owner">${safe(email)}</span>
          <button id="logout" class="text-button" type="button">Sign out</button>
        </div>
      </header>

      <section class="system" aria-labelledby="system-title">
        <div class="system-heading">
          <div class="eyebrow">PRIVATE INSTANCE <span>/</span> SYSTEM STATE</div>
          <h1 id="system-title">System status</h1>
        </div>

        <div class="status-table" aria-live="polite">
          <div class="status-row">
            <span class="status-label">Gateway</span>
            <strong id="gateway-status" class="state state-pending">Checking</strong>
          </div>
          <div class="status-row">
            <span class="status-label">Trading engine</span>
            <strong id="engine-status" class="state state-off">Not connected</strong>
          </div>
          <div class="status-row">
            <span class="status-label">Order execution</span>
            <strong id="execution-status" class="state state-off">Disabled</strong>
          </div>
        </div>

        <div class="system-actions">
          <span id="checked-at" class="timestamp">Status not checked</span>
          <button id="refresh" class="text-button" type="button">Refresh status ↗</button>
        </div>
      </section>

      <footer class="foot">
        <span>autonomous-trading-bot</span>
        <span>Research core · Python</span>
      </footer>
    </main>`;

  const gateway = document.querySelector<HTMLElement>("#gateway-status")!;
  const engine = document.querySelector<HTMLElement>("#engine-status")!;
  const execution = document.querySelector<HTMLElement>("#execution-status")!;
  const checkedAt = document.querySelector<HTMLElement>("#checked-at")!;
  const refresh = document.querySelector<HTMLButtonElement>("#refresh")!;

  const setState = (element: HTMLElement, label: string, state: "ok" | "off" | "error" | "pending") => {
    element.textContent = label;
    element.className = "state state-" + state;
  };

  async function checkStatus() {
    refresh.disabled = true;
    try {
      const response = await fetch("/api/health", {
        credentials: "same-origin",
        cache: "no-store",
        headers: { Accept: "application/json" }
      });
      if (!response.ok) throw new Error("Gateway health check failed");
      const health = await response.json() as Health;
      setState(gateway, health.status === "gateway_online" ? "Online" : "Unavailable",
        health.status === "gateway_online" ? "ok" : "error");
      setState(engine, health.trading_engine === "connected" ? "Connected" : "Not connected",
        health.trading_engine === "connected" ? "ok" : "off");
      setState(execution, health.execution === "enabled" ? "Enabled" : "Disabled",
        health.execution === "enabled" ? "ok" : "off");
      checkedAt.textContent = "Checked " + new Intl.DateTimeFormat(undefined, {
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).format(new Date());
    } catch {
      setState(gateway, "Unavailable", "error");
      setState(engine, "Unknown", "pending");
      setState(execution, "Unknown", "pending");
      checkedAt.textContent = "Health check failed";
    } finally {
      refresh.disabled = false;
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
    <main class="login">
      <header class="topline">
        <a class="wordmark" href="/" aria-label="autonomous-trading-bot">ATB<span>/</span></a>
        <span class="eyebrow">PRIVATE INSTANCE</span>
      </header>
      <section class="login-panel">
        <div class="eyebrow">OWNER AUTHENTICATION</div>
        <h1>Sign in</h1>
        <form id="login-form">
          <label for="password">Workspace password</label>
          <input id="password" name="password" type="password" autocomplete="current-password" maxlength="512" required autofocus>
          <p id="login-error" class="error" role="alert">${safe(message)}</p>
          <button id="login-submit" type="submit">Continue <span>↗</span></button>
        </form>
        <p class="login-note">Access is protected by a signed, HttpOnly session.</p>
      </section>
      <footer class="foot"><span>autonomous-trading-bot</span><span>Private access</span></footer>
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
      button.innerHTML = 'Continue <span>↗</span>';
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
    if (response.status === 401) {
      renderLogin();
      return;
    }
    if (response.status === 503) {
      renderLogin("Authentication is not configured.");
      return;
    }
    if (!response.ok) throw new Error("Gateway unavailable");
    const session = await response.json() as Session;
    if (!session.authenticated || !session.email) throw new Error("Invalid session");
    renderWorkspace(session.email);
  } catch {
    root!.innerHTML = `
      <main class="failure">
        <div class="eyebrow">PRIVATE INSTANCE</div>
        <h1>Gateway unavailable</h1>
        <p>The authenticated service cannot be reached. No demo mode is available.</p>
        <button id="retry" class="text-button" type="button">Retry</button>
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
