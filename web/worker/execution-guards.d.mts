export function isRunCurrent(state: {
  enabled?: number;
  reconciliation_hold?: number;
  run_generation?: number;
  status?: string;
} | null | undefined, generation: number): boolean;
export function canBeginStart(state: {
  enabled?: number;
  status?: string;
  reconciliation_hold?: number;
  run_generation?: number;
} | null | undefined, observedGeneration: number): boolean;
export function canChangeSymbol(currentSymbol: string, nextSymbol: string, botQuantity: number, openProtectionCount: number): boolean;
export function withinNotionalCap(quantity: number, price: number, budget: number, hardCap?: number): boolean;
export function protectionCoversQuantity(childQuantity: number, filledQuantity: number, quantityStep: number): boolean;
export function hasForeignOpenOrders(
  normalOrders: Array<Record<string, unknown>>,
  protectionOrders: Array<Record<string, unknown>>,
  managedOrderIds: Set<string>,
  managedProtectionIds: Set<string>
): boolean;
