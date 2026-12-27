import assert from "node:assert/strict";
import test from "node:test";
import { formatBybitApiFailure, formatBybitHttpFailure, isBybitGeoBlockedError } from "./bybit_http.ts";

test("identifies CloudFront country restrictions and retains request diagnostics", () => {
  const message = formatBybitHttpFailure({
    status: 403,
    body: "The Amazon CloudFront distribution is configured to block access from your country.",
    cfRay: "a7086f9e9d5539eb-FRA",
    server: "cloudflare",
    contentType: "application/json",
    observedEgressIp: "203.0.113.10"
  });
  assert.match(message, /^bybit_geo_blocked:/);
  assert.match(message, /cf-ray=a7086f9e9d5539eb-FRA/);
  assert.match(message, /observed_egress_ip=203\.0\.113\.10/);
  assert.equal(isBybitGeoBlockedError(message), true);
});

test("does not misclassify ordinary Bybit HTTP errors as geo restrictions", () => {
  const message = formatBybitHttpFailure({
    status: 403,
    body: '{"retCode":10005,"retMsg":"Permission denied"}',
    cfRay: "request-id"
  });
  assert.match(message, /^bybit_http_403:/);
  assert.equal(isBybitGeoBlockedError(message), false);
});

test("sanitizes HTML and control characters from upstream error bodies", () => {
  const message = formatBybitHttpFailure({
    status: 502,
    body: "<html><script>secret()</script><b>upstream failed</b>\n"
  });
  assert.match(message, /upstream failed/);
  assert.doesNotMatch(message, /secret|<script|<b>/);
});

test("preserves sanitized Bybit API retMsg and retExtInfo for read diagnostics", () => {
  const message = formatBybitApiFailure(10001, "参数错误", { param: "settleCoin" });
  assert.match(message, /^bybit_api_10001:/);
  assert.match(message, /settleCoin/);
  assert.match(formatBybitApiFailure("10001", "Invalid parameter"), /^bybit_api_10001:/);
});

test("bounds and sanitizes Bybit API diagnostic text", () => {
  const message = formatBybitApiFailure(10001, "<b>bad params</b>\\n" + "x".repeat(500), { detail: "a".repeat(500) });
  assert.match(message, /bad params/);
  assert.doesNotMatch(message, /<b>/);
  assert.ok(message.length < 500);
});
