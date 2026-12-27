type ApiResult = Record<string, any>;

const root = document.querySelector<HTMLDivElement>("#app");
if (!root) throw new Error("Missing application root");

const escapeHtml = (value: unknown) => String(value ?? "").replace(/[&<>"']/g, ch =>
  ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[ch]!)
);

async function request(path: string, method = "GET", body?: unknown): Promise<ApiResult> {
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: body === undefined ? { Accept: "application/json" } : {
      Accept: "application/json",
      "Content-Type": "application/json"
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await response.json().catch(() => ({})) as ApiResult;
  if (!response.ok) throw new Error(String(data.error ?? data.reason ?? "Request failed"));
  return data;
}

function shell(content: string) {
  root!.innerHTML = `
    <main style="max-width:560px;margin:9vh auto;padding:28px;color:#e8edf0;background:#11171b;border:1px solid #29343a;border-radius:16px;font:15px/1.5 system-ui,sans-serif">
      <div style="font-size:12px;letter-spacing:.18em;color:#93a4ad">PRIVATE EXCHANGE GATEWAY</div>
      <h1 style="margin:8px 0 4px;font-size:25px">Secure account connection</h1>
      <p style="margin:0 0 24px;color:#9eabb2">Эта страница нужна только для безопасной привязки Bybit Demo. Управление ботом и отчёты доступны в Telegram.</p>
      ${content}
      <p id="message" role="status" style="min-height:24px;color:#a8bac2"></p>
    </main>`;
}

function showLogin() {
  shell(`
    <form id="login-form">
      <label style="display:block;margin:12px 0 6px;color:#aebbc1" for="password">ACCESS PASSWORD</label>
      <input id="password" type="password" required autocomplete="current-password" style="box-sizing:border-box;width:100%;padding:13px;border:1px solid #34434b;border-radius:8px;background:#0b1013;color:#fff">
      <button style="margin-top:16px;padding:12px 18px;border:0;border-radius:8px;background:#dce7eb;color:#101619;font-weight:700" type="submit">Unlock secure connection</button>
    </form>`);
  root!.querySelector<HTMLFormElement>("#login-form")!.addEventListener("submit", async event => {
    event.preventDefault();
    const message = root!.querySelector<HTMLElement>("#message")!;
    message.textContent = "Проверка доступа…";
    try {
      await request("/api/auth/login", "POST", {
        password: (root!.querySelector<HTMLInputElement>("#password")!).value
      });
      showConnection();
    } catch (error) {
      message.textContent = "Ошибка входа: " + (error instanceof Error ? error.message : "unknown");
    }
  });
}

async function showConnection() {
  shell(`
    <section style="padding:14px;border:1px solid #29383f;border-radius:10px;background:#0b1114;margin-bottom:18px">
      <div style="font-size:12px;color:#93a4ad">VENUE</div>
      <strong>Bybit Demo · Unified · Spot</strong>
      <div id="account-state" style="margin-top:8px;color:#9eabb2">Проверяем подключение…</div>
    </section>
    <form id="connect-form">
      <label style="display:block;margin:12px 0 6px;color:#aebbc1" for="api-key">DEMO API KEY</label>
      <input id="api-key" type="password" required autocomplete="off" maxlength="256" style="box-sizing:border-box;width:100%;padding:13px;border:1px solid #34434b;border-radius:8px;background:#0b1013;color:#fff">
      <label style="display:block;margin:12px 0 6px;color:#aebbc1" for="api-secret">DEMO API SECRET</label>
      <input id="api-secret" type="password" required autocomplete="off" maxlength="256" style="box-sizing:border-box;width:100%;padding:13px;border:1px solid #34434b;border-radius:8px;background:#0b1013;color:#fff">
      <p style="color:#9eabb2;font-size:13px">Используй только Bybit Demo API. Не включай вывод средств и переводы. Ключи шифруются перед сохранением. Никогда не отправляй их сообщением в Telegram.</p>
      <button type="submit" style="margin-top:8px;padding:12px 18px;border:0;border-radius:8px;background:#dce7eb;color:#101619;font-weight:700">Verify &amp; connect</button>
      <button id="disconnect" type="button" style="margin:8px 0 0 8px;padding:12px 18px;border:1px solid #52616a;border-radius:8px;background:transparent;color:#e8edf0">Disconnect</button>
    </form>`);
  const message = root!.querySelector<HTMLElement>("#message")!;
  const accountState = root!.querySelector<HTMLElement>("#account-state")!;
  try {
    const account = await request("/api/demo/account");
    accountState.textContent = account.connected
      ? "🟢 Connected · Equity " + String(account.account?.totalEquity ?? "—") + " USDT"
      : "⚪ Аккаунт пока не подключён";
  } catch {
    accountState.textContent = "⚪ Аккаунт пока не подключён";
  }
  root!.querySelector<HTMLFormElement>("#connect-form")!.addEventListener("submit", async event => {
    event.preventDefault();
    const button = root!.querySelector<HTMLButtonElement>("#connect-form button[type=submit]")!;
    button.disabled = true;
    message.textContent = "Проверяем ключи и сохраняем зашифрованное подключение…";
    try {
      const result = await request("/api/demo/connect", "POST", {
        apiKey: (root!.querySelector<HTMLInputElement>("#api-key")!).value,
        apiSecret: (root!.querySelector<HTMLInputElement>("#api-secret")!).value
      });
      (root!.querySelector<HTMLInputElement>("#api-key")!).value = "";
      (root!.querySelector<HTMLInputElement>("#api-secret")!).value = "";
      accountState.textContent = "🟢 Connected · Equity " + String(result.account?.totalEquity ?? "—") + " USDT";
      message.textContent = "Bybit Demo подключён. Возвращайся в Telegram и используй /status.";
    } catch (error) {
      message.textContent = "Подключение не выполнено: " + (error instanceof Error ? error.message : "unknown");
    } finally {
      button.disabled = false;
    }
  });
  root!.querySelector<HTMLButtonElement>("#disconnect")!.addEventListener("click", async () => {
    if (!confirm("Отключить сохранённые ключи Bybit Demo?")) return;
    try {
      await request("/api/demo/disconnect", "POST", {});
      accountState.textContent = "⚪ Аккаунт отключён";
      message.textContent = "Ключи удалены из защищённого хранилища.";
    } catch (error) {
      message.textContent = "Отключение не выполнено: " + (error instanceof Error ? error.message : "unknown");
    }
  });
}

shell("<p>Проверяем защищённую сессию…</p>");
request("/api/session").then(() => showConnection()).catch(() => showLogin());
