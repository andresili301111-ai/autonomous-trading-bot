import assert from "node:assert/strict";
import test from "node:test";
import { hasSpotTradePermission } from "./demo_capabilities.ts";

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
