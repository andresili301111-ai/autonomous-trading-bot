import assert from "node:assert/strict";
import test from "node:test";
import { maxSpotEntryQtyWithMarketProtection, sizeSpotLimitQtyAtAsk } from "./spot_sizing.ts";

const SCALE = 10n ** 18n;
function units(value) {
  const [whole, fraction = ""] = String(value).split(".");
  return BigInt(whole) * SCALE + BigInt((fraction + "0".repeat(18)).slice(0, 18));
}
function decimal(value) {
  const whole = value / SCALE;
  const fraction = String(value % SCALE).padStart(18, "0").replace(/0+$/, "");
  return fraction ? whole + "." + fraction : String(whole);
}

test("reduces quantity when final Ask is higher than the signal reference price", () => {
  const qty = sizeSpotLimitQtyAtAsk(units("10"), units("101"), units("0.001"),
    units("0.001"), units("5"));
  assert.equal(decimal(qty), "0.099");
  assert.ok(qty * units("101") / SCALE <= units("10"));
});

test("recalculates quantity upward when Ask improves without exceeding approved quote budget", () => {
  const qty = sizeSpotLimitQtyAtAsk(units("10"), units("99"), units("0.001"),
    units("0.001"), units("5"));
  assert.equal(decimal(qty), "0.101");
  assert.ok(qty * units("99") / SCALE <= units("10"));
});

test("enforces exchange minimum quantity and minimum notional", () => {
  assert.equal(sizeSpotLimitQtyAtAsk(units("1"), units("100"), units("0.01"),
    units("0.02"), units("5")), 0n);
  assert.equal(sizeSpotLimitQtyAtAsk(units("10"), units("100"), units("0.001"),
    units("0.001"), units("11")), 0n);
});

test("enforces exchange maximum quantity", () => {
  const qty = sizeSpotLimitQtyAtAsk(units("10"), units("100"), units("0.001"),
    units("0.001"), units("5"), units("0.05"));
  assert.equal(decimal(qty), "0.05");
});

test("fails closed for invalid sizing inputs", () => {
  assert.equal(sizeSpotLimitQtyAtAsk(units("10"), 0n, units("0.001"), 0n, 0n), 0n);
  assert.equal(sizeSpotLimitQtyAtAsk(units("10"), units("100"), 0n, 0n, 0n), 0n);
});

test("caps protected Spot limit entry by the smaller market TP/SL exit limit", () => {
  assert.equal(maxSpotEntryQtyWithMarketProtection(units("1"), units("0.5")), units("0.5"));
  assert.equal(maxSpotEntryQtyWithMarketProtection(units("0.25"), units("0.5")), units("0.25"));
});

test("fails closed when either Bybit order-type quantity cap is unavailable", () => {
  assert.equal(maxSpotEntryQtyWithMarketProtection(units("1"), 0n), 0n);
  assert.equal(maxSpotEntryQtyWithMarketProtection(0n, units("1")), 0n);
});
