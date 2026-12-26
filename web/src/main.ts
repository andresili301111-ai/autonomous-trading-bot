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
    <main class="app">
      <div class="topline">
        <span class="name">autonomous-trading-bot</span>
        <div class="account">
          <span>${escapeHtml(email)}</span>
          <button id="logout" type="button">Sign out</button>
        </div>
      </div>
      <div class="status" aria-live="polite">
        <div><span>Gateway</span><strong id="gateway">Checking</strong></div>
        <div><span>Trading engine</span><strong id="engine">Checking</strong></div>
        <div><span>Order execution</span><strong id="execution">Checking</strong></div>
      </div>
      <div class="actions">
        <span id="updated">—</span>
        <button id="refresh" type="button">Refresh</button>
      </div>
    </main>`;

  const gateway = document.querySelector<HTMLElement>("#gateway")!;
  const engine = document.querySelector<HTMLElement>("#engine")!;
  const execution = document.querySelector<HTMLElement>("#execution")!;
  const updated = document.querySelector<HTMLElement>("#updated")!;
  const refresh = document.querySelector<HTMLButtonElement>("#refresh")!;

  async function checkStatus() {
    refresh.disabled = true;
    try {
      const response = await fetch("/api/health", {
        credentials: "same-origin",
        cache: "no-store",
        headers: { Accept: "application/json" }
      });
      if (!response.ok) throw new Error("Health check failed");
      const health = await response.json() as Health;
      gateway.textContent = health.status === "gateway_online" ? "Online" : "Unavailable";
      engine.textContent = health.trading_engine === "connected" ? "Connected" : "Not connected";
      execution.textContent = health.execution === "enabled" ? "Enabled" : "Disabled";
      updated.textContent = new Intl.DateTimeFormat(undefined, {
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).format(new Date());
    } catch {
      gateway.textContent = "Unavailable";
      engine.textContent = "Unknown";
      execution.textContent = "Unknown";
      updated.textContent = "Status unavailable";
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
    <main class="app login">
      <div class="name">autonomous-trading-bot</div>
      <form id="login-form">
        <label for="password">Password</label>
        <input id="password" name="password" type="password" autocomplete="current-password" maxlength="512" required autofocus>
        <p id="login-error" role="alert">${escapeHtml(message)}</p>
        <button id="login-submit" type="submit">Sign in</button>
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
      button.textContent = "Sign in";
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
      <main class="app failure">
        <div class="name">autonomous-trading-bot</div>
        <p>Gateway unavailable</p>
        <button id="retry" type="button">Retry</button>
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
