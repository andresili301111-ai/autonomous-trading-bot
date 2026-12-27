export function isCurrentRun(state, generation) {
  return state?.enabled === 1 &&
    state?.reconciliation_hold === 0 &&
    state?.generation === generation &&
    state?.status !== "stopping";
}

export function withinAskDeviation(mark, ask, maximum = 0.0025) {
  const values = [mark, ask, maximum].map(Number);
  if (!values.every(Number.isFinite) || values[0] <= 0 || values[1] <= 0 || values[2] < 0) return false;
  return Math.abs(values[1] - values[0]) / values[0] <= values[2] + 1e-12;
}

export function withinNotionalCap(quantity, ask, configuredBudget, equity, availableQuote, hardCap = 25) {
  const values = [quantity, ask, configuredBudget, equity, availableQuote, hardCap].map(Number);
  if (!values.every(Number.isFinite) || values.some((value) => value <= 0)) return false;
  const cap = Math.min(values[2], values[3] * 0.2, values[4], values[5]);
  return values[0] * values[1] <= cap + 1e-8;
}

export function protectionMatchesQuantity(childQuantity, positionQuantity, quantityStep) {
  const child = Number(childQuantity);
  const position = Number(positionQuantity);
  const step = Number(quantityStep);
  if (![child, position, step].every(Number.isFinite) || child <= 0 || position <= 0) return false;
  const tolerance = step > 0 ? step / 2 : Math.max(position * 1e-8, 1e-12);
  return Math.abs(child - position) <= tolerance;
}

export function hasForeignOpenOrders(normalOrders, protectionOrders, managedOrderIds, managedProtectionIds) {
  const all = [...normalOrders, ...protectionOrders];
  return all.some((item) => {
    const orderId = String(item.orderId ?? "");
    const orderLinkId = String(item.orderLinkId ?? "");
    return !managedOrderIds.has(orderId) &&
      !managedOrderIds.has(orderLinkId) &&
      !managedProtectionIds.has(orderId) &&
      !managedProtectionIds.has(orderLinkId);
  });
}
