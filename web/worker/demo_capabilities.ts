export function hasSpotTradePermission(permissions: unknown): boolean {
  if (!permissions || typeof permissions !== "object") return false;
  const spot = (permissions as { Spot?: unknown }).Spot;
  return Array.isArray(spot) && spot.includes("SpotTrade");
}

export function hasUnmanagedBaseBalance(exchangeBalance: bigint, botOwnedBalance: bigint): boolean {
  return exchangeBalance > botOwnedBalance;
}

export function hasBaseInventoryShortfall(exchangeBalance: bigint, botOwnedBalance: bigint): boolean {
  return exchangeBalance < botOwnedBalance;
}

export function isDemoPermissionLookupUnavailable(error: unknown): boolean {
  return error instanceof Error && error.message === "bybit_api_10005";
}
