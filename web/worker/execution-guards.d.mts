export function isCurrentRun(state: {
  enabled?: number;
  reconciliation_hold?: number;
  generation?: number;
  status?: string;
} | null | undefined, generation: number): boolean;
export function withinAskDeviation(mark: number, ask: number, maximum?: number): boolean;
export function withinNotionalCap(quantity: number, ask: number, configuredBudget: number, equity: number, availableQuote: number, hardCap?: number): boolean;
export function protectionMatchesQuantity(childQuantity: number, positionQuantity: number, quantityStep: number): boolean;
export function hasForeignOpenOrders(
  normalOrders: Array<Record<string, unknown>>,
  protectionOrders: Array<Record<string, unknown>>,
  managedOrderIds: Set<string>,
  managedProtectionIds: Set<string>
): boolean;
