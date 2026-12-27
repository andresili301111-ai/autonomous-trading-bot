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

test("ignores external base dust below the exchange minimum quantity", () => {
  const dust = 5_700_000_000n; // 0.0000000057
  assert.equal(hasMaterialExternalBaseInventory(dust, 0n, 10_000_000_000n, 5n * SCALE, 90_000n * SCALE), false);
});

test("ignores external base balance below the exchange minimum notional", () => {
  const qty = 10_000_000_000_000n; // 0.00001
  assert.equal(hasMaterialExternalBaseInventory(qty, 0n, 10_000_000_000n, 5n * SCALE, 90_000n * SCALE), false);
});

test("counts external base inventory only when both exchange minimums are met", () => {
  const qty = 1_000_000_000_000_000n; // 0.001 BTC
  assert.equal(hasMaterialExternalBaseInventory(qty, 0n, 10_000_000_000n, 5n * SCALE, 90_000n * SCALE), true);
});

test("does not classify a bot-owned balance as external inventory", () => {
  const qty = 1_000_000_000_000_000n;
  assert.equal(hasMaterialExternalBaseInventory(qty, qty, 10_000_000_000n, 5n * SCALE, 90_000n * SCALE), false);
});

test("fails closed when exchange minimum metadata is missing", () => {
  assert.equal(hasMaterialExternalBaseInventory(5_700_000_000n, 0n, 0n, 5n * SCALE, 90_000n * SCALE), true);
  assert.equal(hasMaterialExternalBaseInventory(5_700_000_000n, 0n, 10_000_000_000n, 0n, 90_000n * SCALE), true);
});

test("recognizes only the Demo permission-metadata endpoint denial as unavailable", () => {
  assert.equal(isDemoPermissionLookupUnavailable(new Error("bybit_api_10005")), true);
  assert.equal(isDemoPermissionLookupUnavailable(new Error("bybit_api_10003")), false);
  assert.equal(isDemoPermissionLookupUnavailable("bybit_api_10005"), false);
});
