import assert from "node:assert/strict";
import test from "node:test";
import { hasSpotTradePermission, hasBaseInventoryShortfall, hasMaterialExternalBaseInventory, isDemoPermissionLookupUnavailable } from "./demo_capabilities.ts";

test("accepts a key with SpotTrade permission", () => {
  assert.equal(hasSpotTradePermission({ Spot: ["SpotTrade"] }), true);
});

test("rejects a derivatives-only key for the Spot website flow", () => {
  assert.equal(hasSpotTradePermission({ ContractTrade: ["Order", "Position"] }), false);
});

test("rejects read-only or malformed permission data", () => {
  assert.equal(hasSpotTradePermission({ Spot: [] }), false);
  assert.equal(hasSpotTradePermission(null), false);
  assert.equal(hasSpotTradePermission({ Spot: "SpotTrade" }), false);
});

test("allows external Demo base inventory while still detecting a bot inventory shortfall", () => {
  assert.equal(hasBaseInventoryShortfall(100n, 0n), false);
  assert.equal(hasBaseInventoryShortfall(100n, 80n), false);
  assert.equal(hasBaseInventoryShortfall(80n, 100n), true);
  assert.equal(hasBaseInventoryShortfall(100n, 100n), false);
});

const SCALE = 10n ** 18n;
const BTC_STEP = 1_000_000_000_000n; // 0.000001 BTC
const MIN_NOTIONAL = 5n * SCALE;
const MARK_PRICE = 90_000n * SCALE;

test("ignores external base dust below the exchange quantity step", () => {
  const dust = 5_700_000_000n; // 0.0000000057 BTC
  assert.equal(hasMaterialExternalBaseInventory(dust, 0n, BTC_STEP, MIN_NOTIONAL, MARK_PRICE), false);
});

test("ignores external base balance below the exchange minimum notional", () => {
  const qty = 10_000_000_000_000n; // 0.00001 BTC
  assert.equal(hasMaterialExternalBaseInventory(qty, 0n, BTC_STEP, MIN_NOTIONAL, MARK_PRICE), false);
});

test("rounds external quantity down before checking minimum notional", () => {
  const qty = 55_560_000_000_000n; // raw value $5.0004; step-rounded value $4.95
  assert.equal(hasMaterialExternalBaseInventory(qty, 0n, BTC_STEP, MIN_NOTIONAL, MARK_PRICE), false);
});

test("counts external base inventory only when rounded quantity meets minimum notional", () => {
  const qty = 56_000_000_000_000n; // 0.000056 BTC, $5.04
  assert.equal(hasMaterialExternalBaseInventory(qty, 0n, BTC_STEP, MIN_NOTIONAL, MARK_PRICE), true);
});

test("does not classify a bot-owned balance as external inventory", () => {
  const qty = 1_000_000_000_000_000n;
  assert.equal(hasMaterialExternalBaseInventory(qty, qty, BTC_STEP, MIN_NOTIONAL, MARK_PRICE), false);
});

test("fails closed when exchange minimum metadata is missing", () => {
  assert.equal(hasMaterialExternalBaseInventory(5_700_000_000n, 0n, 0n, MIN_NOTIONAL, MARK_PRICE), true);
  assert.equal(hasMaterialExternalBaseInventory(5_700_000_000n, 0n, BTC_STEP, 0n, MARK_PRICE), true);
});

test("recognizes only the Demo permission-metadata endpoint denial as unavailable", () => {
  assert.equal(isDemoPermissionLookupUnavailable(new Error("bybit_api_10005")), true);
  assert.equal(isDemoPermissionLookupUnavailable(new Error("bybit_api_10005: Permission denied")), true);
  assert.equal(isDemoPermissionLookupUnavailable(new Error("bybit_api_10003")), false);
  assert.equal(isDemoPermissionLookupUnavailable("bybit_api_10005"), false);
});
