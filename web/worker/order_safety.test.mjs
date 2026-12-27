import assert from "node:assert/strict";
import test from "node:test";
import { hasForeignProtectionOrders } from "./order_safety.ts";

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
