const WEBHOOK_PATH = "/telegram/webhook";

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

function constantTimeEqual(left, right) {
  if (typeof left !== "string" || typeof right !== "string") return false;

  const encoder = new TextEncoder();
  const a = encoder.encode(left);
  const b = encoder.encode(right);
  let difference = a.length ^ b.length;
  const length = Math.max(a.length, b.length);

  for (let i = 0; i < length; i += 1) {
    difference |= (a[i] ?? 0) ^ (b[i] ?? 0);
  }

  return difference === 0;
}

function validBackendUrl(value) {
  if (typeof value !== "string" || value.length === 0) return null;

  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password) return null;
    return url;
  } catch {
    return null;
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/health" && request.method === "GET") {
      return json({
        ok: true,
        service: "autonomous-trading-bot-gateway",
        webhook_configured: Boolean(env.TELEGRAM_WEBHOOK_SECRET),
        backend_configured: Boolean(
          validBackendUrl(env.BOT_BACKEND_URL) && env.BOT_BACKEND_TOKEN,
        ),
      });
    }

    if (url.pathname !== WEBHOOK_PATH) {
      return json({ ok: false, error: "not_found" }, 404);
    }

    if (request.method !== "POST") {
      return json({ ok: false, error: "method_not_allowed" }, 405);
    }

    if (
      !env.TELEGRAM_WEBHOOK_SECRET ||
      !constantTimeEqual(
        request.headers.get("X-Telegram-Bot-Api-Secret-Token"),
        env.TELEGRAM_WEBHOOK_SECRET,
      )
    ) {
      return json({ ok: false, error: "unauthorized" }, 401);
    }

    const backendUrl = validBackendUrl(env.BOT_BACKEND_URL);
    if (!backendUrl || !env.BOT_BACKEND_TOKEN) {
      // Return a retryable error until the Python backend is configured.
      return json({ ok: false, error: "backend_not_configured" }, 503);
    }

    let body;
    let updateId;
    try {
      body = await request.text();
      const update = JSON.parse(body);
      if (
        update === null ||
        typeof update !== "object" ||
        Array.isArray(update) ||
        !Number.isSafeInteger(update.update_id)
      ) {
        return json({ ok: false, error: "invalid_telegram_update" }, 400);
      }
      updateId = String(update.update_id);
    } catch {
      return json({ ok: false, error: "invalid_json" }, 400);
    }

    try {
      const backendResponse = await fetch(backendUrl, {
        method: "POST",
        redirect: "error",
        headers: {
          "content-type": "application/json",
          authorization: `Bearer ${env.BOT_BACKEND_TOKEN}`,
          "x-telegram-update-id": updateId,
          "idempotency-key": `telegram-update-${updateId}`,
        },
        body,
      });

      if (!backendResponse.ok) {
        return json({ ok: false, error: "backend_unavailable" }, 502);
      }

      return json({ ok: true });
    } catch {
      return json({ ok: false, error: "backend_unreachable" }, 502);
    }
  },
};
