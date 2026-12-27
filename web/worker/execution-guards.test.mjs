import test from "node:test";
import assert from "node:assert/strict";
import {
  isRunCurrent, canBeginStart, canChangeSymbol, withinNotionalCap,
  protectionCoversQuantity, hasForeignOpenOrders
} from "./execution-guards.mjs";

test("a stopped or superseded run cannot submit an order", () => {
  assert.equal(isRunCurrent({enabled:0,status:"stopped",reconciliation_hold:0,run_generation:8},7),false);
  assert.equal(isRunCurrent({enabled:1,status:"running",reconciliation_hold:0,run_generation:8},7),false);
  assert.equal(isRunCurrent({enabled:1,status:"stopping",reconciliation_hold:0,run_generation:8},8),false);
  assert.equal(isRunCurrent({enabled:1,status:"running",reconciliation_hold:0,run_generation:8},8),true);
});

test("a concurrent Start cannot pass while another Start or Stop changed state", () => {
  assert.equal(canBeginStart({enabled:0,status:"stopped",reconciliation_hold:0,run_generation:4},4),true);
  assert.equal(canBeginStart({enabled:1,status:"running",reconciliation_hold:0,run_generation:4},4),false);
  assert.equal(canBeginStart({enabled:0,status:"stopping",reconciliation_hold:0,run_generation:5},4),false);
  assert.equal(canBeginStart({enabled:0,status:"stopped",reconciliation_hold:1,run_generation:4},4),false);
});

test("symbol changes are blocked while bot inventory or protective orders remain", () => {
  assert.equal(canChangeSymbol("BTCUSDT","ETHUSDT",0,0),true);
  assert.equal(canChangeSymbol("BTCUSDT","BTCUSDT",0.1,2),true);
  assert.equal(canChangeSymbol("BTCUSDT","ETHUSDT",0.1,0),false);
  assert.equal(canChangeSymbol("BTCUSDT","ETHUSDT",0,1),false);
});

test("buy notional is capped at the executable ask and operator budget", () => {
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

test("unmanaged open orders on another Spot symbol block the bot account-wide", () => {
  const normal = [{symbol:"ETHUSDT",orderId:"manual-1",orderLinkId:""}];
  const protection = [];
  assert.equal(hasForeignOpenOrders(normal,protection,new Set(),new Set()),true);
  assert.equal(hasForeignOpenOrders(normal,protection,new Set(["manual-1"]),new Set()),false);
});
