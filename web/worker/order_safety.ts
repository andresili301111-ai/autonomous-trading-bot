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
