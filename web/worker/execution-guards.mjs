export function isRunCurrent(state, generation) {
  return state?.enabled === 1 &&
    state?.reconciliation_hold === 0 &&
    state?.run_generation === generation &&
    state?.status !== "stopping";
}

export function withinNotionalCap(quantity, price, budget, hardCap = 25) {
  const values = [quantity, price, budget, hardCap].map(Number);
  if (!values.every(Number.isFinite) || values.some((value) => value <= 0)) return false;
  return values[0] * values[1] <= Math.min(values[2], values[3]) + 1e-8;
}

export function protectionCoversQuantity(childQuantity, filledQuantity, quantityStep) {
  const child = Number(childQuantity);
  const filled = Number(filledQuantity);
  const step = Number(quantityStep);
  if (![child, filled, step].every(Number.isFinite) || child <= 0 || filled <= 0) return false;
  const tolerance = step > 0 ? step / 2 : Math.max(filled * 1e-8, 1e-12);
  return child + tolerance >= filled;
}
