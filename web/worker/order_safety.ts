export type ProtectionOrderIdentity = { orderId?: unknown };

export function hasForeignProtectionOrders(
  protectionOrders: readonly ProtectionOrderIdentity[],
  managedOrderIds: ReadonlySet<string>,
): boolean {
  return protectionOrders.some(order =>
    !managedOrderIds.has(String(order.orderId ?? "")),
  );
}

export function hasProtectionShortfall(protectedQuantity: bigint, inventoryQuantity: bigint): boolean {
  return protectedQuantity < inventoryQuantity;
}

/**
 * A venue rejection is definitive only before the create-order acknowledgement.
 * Once the venue has acknowledged an order, a later read/reconciliation failure
 * must never rewrite that accepted order as rejected.
 */
export function orderFailureDisposition(
  submitAcknowledged: boolean,
  isVenueRejection: boolean
): "accepted" | "rejected" | "unknown" {
  if (submitAcknowledged) return "accepted";
  return isVenueRejection ? "rejected" : "unknown";
}
