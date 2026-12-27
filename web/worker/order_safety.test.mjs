import assert from "node:assert/strict";
import test from "node:test";
import { hasForeignProtectionOrders, hasProtectionShortfall, orderFailureDisposition } from "./order_safety.ts";

test("flags a protection order that is not owned by this bot", () => {
  const orders = [{ orderId: "managed-1" }, { orderId: "foreign-2" }];
  assert.equal(hasForeignProtectionOrders(orders, new Set(["managed-1"])), true);
});

test("accepts protection orders only when every order is managed", () => {
  const orders = [{ orderId: "managed-1" }, { orderId: "managed-2" }];
  assert.equal(hasForeignProtectionOrders(orders, new Set(["managed-1", "managed-2"])), false);
});

test("fails closed when a protection order has no exchange order id", () => {
  assert.equal(hasForeignProtectionOrders([{}], new Set()), true);
});

test("an empty protection-order list is safe", () => {
  assert.equal(hasForeignProtectionOrders([], new Set()), false);
});

test("detects any positive unprotected inventory without a fixed decimal tolerance", () => {
  assert.equal(hasProtectionShortfall(999999999999999999n, 1000000000000000000n), true);
  assert.equal(hasProtectionShortfall(1000000000000000000n, 1000000000000000000n), false);
  assert.equal(hasProtectionShortfall(1000000000000000001n, 1000000000000000000n), false);
});

test("does not turn a post-acknowledgement API read error into an order rejection", () => {
  assert.equal(orderFailureDisposition(true, true), "accepted");
  assert.equal(orderFailureDisposition(true, false), "accepted");
});

test("only a definitive venue rejection during order creation is rejected", () => {
  assert.equal(orderFailureDisposition(false, true), "rejected");
  assert.equal(orderFailureDisposition(false, false), "unknown");
});
