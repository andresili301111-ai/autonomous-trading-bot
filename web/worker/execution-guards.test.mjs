import test from "node:test";
import assert from "node:assert/strict";
import { isRunCurrent, withinNotionalCap, protectionCoversQuantity } from "./execution-guards.mjs";

test("a stopped or superseded run cannot submit an order", () => {
  assert.equal(isRunCurrent({enabled:0,status:"stopped",reconciliation_hold:0,run_generation:8},7),false);
  assert.equal(isRunCurrent({enabled:1,status:"running",reconciliation_hold:0,run_generation:8},7),false);
  assert.equal(isRunCurrent({enabled:1,status:"stopping",reconciliation_hold:0,run_generation:8},8),false);
  assert.equal(isRunCurrent({enabled:1,status:"running",reconciliation_hold:0,run_generation:8},8),true);
});

test("buy notional is capped at the executable ask, not the last price", () => {
  assert.equal(withinNotionalCap(0.1,110,10,25),false);
  assert.equal(withinNotionalCap(0.0909,110,10,25),true);
  assert.equal(withinNotionalCap(0.1,100,10,25),true);
  assert.equal(withinNotionalCap(0.1,100,30,25),true);
});

test("each OCO leg must cover the full filled position within venue precision", () => {
  assert.equal(protectionCoversQuantity("0.01","0.10","0.00001"),false);
  assert.equal(protectionCoversQuantity("0.09999","0.10","0.00001"),false);
  assert.equal(protectionCoversQuantity("0.10","0.10","0.00001"),true);
});
