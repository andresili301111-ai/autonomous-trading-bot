import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/worker/index.js";

const secret = "test-webhook-secret";
const baseEnv = {
  TELEGRAM_WEBHOOK_SECRET: secret,
  BOT_BACKEND_URL: "https://bot-backend.example.com/telegram/update",
  BOT_BACKEND_TOKEN: "test-backend-token",
};

function makeRequest(path, { method = "GET", headers = {}, body } = {}) {
  return new Request(`https://gateway.example.com${path}`, {
    method,
    headers,
    body,
  });
}

test("health reports configuration without exposing secrets", async () => {
  const response = await worker.fetch(makeRequest("/health"), baseEnv);
  const body = await response.json();

  assert.equal(response.status, 200);
  assert.equal(body.ok, true);
  assert.equal(body.webhook_configured, true);
  assert.equal(body.backend_configured, true);
  assert.equal(JSON.stringify(body).includes(secret), false);
  assert.equal(JSON.stringify(body).includes(baseEnv.BOT_BACKEND_TOKEN), false);
});

test("rejects webhook requests with an invalid secret", async () => {
  const response = await worker.fetch(
    makeRequest("/telegram/webhook", {
      method: "POST",
      headers: { "X-Telegram-Bot-Api-Secret-Token": "wrong" },
      body: JSON.stringify({ update_id: 1 }),
    }),
    baseEnv,
  );

  assert.equal(response.status, 401);
});

test("returns retryable 503 while the backend is not configured", async () => {
  const response = await worker.fetch(
    makeRequest("/telegram/webhook", {
      method: "POST",
      headers: { "X-Telegram-Bot-Api-Secret-Token": secret },
      body: JSON.stringify({ update_id: 1 }),
    }),
    { TELEGRAM_WEBHOOK_SECRET: secret },
  );

  assert.equal(response.status, 503);
});

test("rejects malformed Telegram updates", async () => {
  const response = await worker.fetch(
    makeRequest("/telegram/webhook", {
      method: "POST",
      headers: { "X-Telegram-Bot-Api-Secret-Token": secret },
      body: JSON.stringify({ message: "missing update_id" }),
    }),
    baseEnv,
  );

  assert.equal(response.status, 400);
});

test("forwards a valid update with backend auth and idempotency key", async () => {
  const originalFetch = globalThis.fetch;
  let forwarded;
  globalThis.fetch = async (url, options) => {
    forwarded = { url: String(url), options };
    return new Response(null, { status: 204 });
  };

  try {
    const response = await worker.fetch(
      makeRequest("/telegram/webhook", {
        method: "POST",
        headers: { "X-Telegram-Bot-Api-Secret-Token": secret },
        body: JSON.stringify({ update_id: 42, message: { text: "hello" } }),
      }),
      baseEnv,
    );

    assert.equal(response.status, 200);
    assert.equal(forwarded.url, baseEnv.BOT_BACKEND_URL);
    assert.equal(forwarded.options.headers.authorization, `Bearer ${baseEnv.BOT_BACKEND_TOKEN}`);
    assert.equal(forwarded.options.headers["idempotency-key"], "telegram-update-42");
    assert.equal(forwarded.options.headers["x-telegram-update-id"], "42");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("rejects non-HTTPS backend URLs", async () => {
  const response = await worker.fetch(
    makeRequest("/telegram/webhook", {
      method: "POST",
      headers: { "X-Telegram-Bot-Api-Secret-Token": secret },
      body: JSON.stringify({ update_id: 7 }),
    }),
    { ...baseEnv, BOT_BACKEND_URL: "http://insecure.example.com/update" },
  );

  assert.equal(response.status, 503);
});

test("returns 404 for unknown paths", async () => {
  const response = await worker.fetch(makeRequest("/unknown"), baseEnv);
  assert.equal(response.status, 404);
});
