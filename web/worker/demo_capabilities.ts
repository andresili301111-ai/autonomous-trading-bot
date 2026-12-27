export function hasSpotTradePermission(permissions: unknown): boolean {
  if (!permissions || typeof permissions !== "object") return false;
  const spot = (permissions as { Spot?: unknown }).Spot;
  return Array.isArray(spot) && spot.includes("SpotTrade");
}

export function hasBaseInventoryShortfall(exchangeBalance: bigint, botOwnedBalance: bigint): boolean {
  return exchangeBalance < botOwnedBalance;
}

const DECIMAL_SCALE = 10n ** 18n;

export function hasMaterialExternalBaseInventory(
  exchangeBalance: bigint,
  botOwnedBalance: bigint,
  qtyStep: bigint,
  minNotional: bigint,
  markPrice: bigint
): boolean {
  const externalQty = exchangeBalance > botOwnedBalance ? exchangeBalance - botOwnedBalance : 0n;
  if (externalQty <= 0n) return false;

  // Missing exchange filters must fail closed: never classify a positive balance as dust
  // unless both the quantity step and minimum notional are known.
  if (qtyStep <= 0n || minNotional <= 0n || markPrice <= 0n) return true;

  // Assess only the amount that can actually be submitted after venue precision rounding.
  const tradableQty = externalQty / qtyStep * qtyStep;
  if (tradableQty <= 0n) return false;
  return tradableQty * markPrice >= minNotional * DECIMAL_SCALE;
}

export function isDemoPermissionLookupUnavailable(error: unknown): boolean {
  return error instanceof Error &&
    (error.message === "bybit_api_10005" || error.message.startsWith("bybit_api_10005:"));
}
