import assert from "node:assert/strict";
import test from "node:test";
import { hasSpotTradePermission, hasUnmanagedBaseBalance, hasBaseInventoryShortfall, isDemoPermissionLookupUnavailable } from "./demo_capabilities.ts";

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


test("flags exchange base inventory not fully represented by bot ledger", () => {
  assert.equal(hasUnmanagedBaseBalance(100n, 0n), true);
  assert.equal(hasUnmanagedBaseBalance(100n, 80n), true);
  assert.equal(hasUnmanagedBaseBalance(80n, 100n), false);
});

test("allows the exchange balance to exactly match bot-owned inventory", () => {
  assert.equal(hasUnmanagedBaseBalance(0n, 0n), false);
  assert.equal(hasUnmanagedBaseBalance(100n, 100n), false);
});


test("distinguishes an exchange inventory shortfall from external inventory", () => {
  assert.equal(hasBaseInventoryShortfall(80n, 100n), true);
  assert.equal(hasBaseInventoryShortfall(100n, 100n), false);
  assert.equal(hasBaseInventoryShortfall(100n, 80n), false);
});

test("recognizes only the Demo permission-metadata endpoint denial as unavailable", () => {
  assert.equal(isDemoPermissionLookupUnavailable(new Error("bybit_api_10005")), true);
  assert.equal(isDemoPermissionLookupUnavailable(new Error("bybit_api_10003")), false);
  assert.equal(isDemoPermissionLookupUnavailable("bybit_api_10005"), false);
});
