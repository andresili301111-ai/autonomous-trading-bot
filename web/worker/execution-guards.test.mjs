import test from "node:test";
import assert from "node:assert/strict";
import {
  isCurrentRun, withinAskDeviation, withinNotionalCap,
  protectionMatchesQuantity, hasForeignOpenOrders
} from "./execution-guards.mjs";

test("an invalidated generation cannot submit after Stop", () => {
  assert.equal(isCurrentRun({enabled:0,status:"stopping",reconciliation_hold:0,generation:8},7),false);
  assert.equal(isCurrentRun({enabled:1,status:"running",reconciliation_hold:0,generation:8},7),false);
  assert.equal(isCurrentRun({enabled:1,status:"running",reconciliation_hold:0,generation:8},8),true);
});

test("executable ask must stay within the maximum deviation from last price", () => {
  assert.equal(withinAskDeviation(100,100.2,0.0025),true);
  assert.equal(withinAskDeviation(100,100.26,0.0025),false);
  assert.equal(withinAskDeviation(100,103.9,0.0025),false);
});

test("notional uses ask price and all independent risk limits", () => {
  assert.equal(withinNotionalCap(0.1,110,10,100,100,25),false);
  assert.equal(withinNotionalCap(0.09,110,10,100,100,25),true);
  assert.equal(withinNotionalCap(0.2,100,25,100,100,25),true);
  assert.equal(withinNotionalCap(0.21,100,25,100,100,25),false);
  assert.equal(withinNotionalCap(0.1,100,25,1000,9,25),false);
});

test("protective order quantity must match actual remaining inventory", () => {
  assert.equal(protectionMatchesQuantity("0.1","0.1","0.00001"),true);
  assert.equal(protectionMatchesQuantity("0.09999","0.1","0.00001"),false);
  assert.equal(protectionMatchesQuantity("0.1001","0.1","0.00001"),false);
});

test("unmanaged orders on any Spot symbol are detected", () => {
  const normal = [{symbol:"ETHUSDT",orderId:"manual-1",orderLinkId:""}];
  assert.equal(hasForeignOpenOrders(normal,[],new Set(),new Set()),true);
  assert.equal(hasForeignOpenOrders(normal,[],new Set(["manual-1"]),new Set()),false);
});
