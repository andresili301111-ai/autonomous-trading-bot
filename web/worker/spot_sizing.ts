const DECIMAL_SCALE = 10n ** 18n;

/**
 * Floors a Spot limit-buy quantity to the venue step using the final Ask.
 * The quote budget is already risk-approved upstream; this function can only
 * return a quantity whose quote cost is at or below that budget.
 */
export function sizeSpotLimitQtyAtAsk(
  approvedQuoteUnits: bigint,
  askPriceUnits: bigint,
  qtyStepUnits: bigint,
  minQtyUnits: bigint,
  minNotionalUnits: bigint,
  maxQtyUnits: bigint = 0n
): bigint {
  if (approvedQuoteUnits <= 0n || askPriceUnits <= 0n || qtyStepUnits <= 0n ||
      minQtyUnits < 0n || minNotionalUnits < 0n || maxQtyUnits < 0n) return 0n;

  const maxQtyByBudget = approvedQuoteUnits * DECIMAL_SCALE / askPriceUnits;
  let quantity = maxQtyByBudget / qtyStepUnits * qtyStepUnits;
  if (maxQtyUnits > 0n && quantity > maxQtyUnits) {
    quantity = maxQtyUnits / qtyStepUnits * qtyStepUnits;
  }
  if (quantity < minQtyUnits) return 0n;

  const notional = quantity * askPriceUnits / DECIMAL_SCALE;
  if (notional < minNotionalUnits || notional > approvedQuoteUnits) return 0n;
  return quantity;
}
