import type { Ingredient, PurchaseOrder } from "@/lib/api/inventory";
import { isDecimal, lineCostMinor, subtractDecimal, toScaled } from "@/lib/backoffice/decimal";

/** Line total in minor units: quantity × unit price, half-up (matches the PO PDF). */
export function lineTotalMinor(quantity: string, unitPriceMinor: number): number {
  if (!isDecimal(quantity)) return 0;
  return lineCostMinor(quantity, "1", String(unitPriceMinor));
}

export function orderTotalMinor(order: Pick<PurchaseOrder, "lines">): number {
  return order.lines.reduce((sum, line) => sum + lineTotalMinor(line.quantity, line.unit_price.amount), 0);
}

/** What is still to come on a line (never negative). */
export function remainingQuantity(line: PurchaseOrder["lines"][number]): string {
  return subtractDecimal(line.quantity, line.received_quantity, { clamp: true });
}

/**
 * A sensible default price per purchase unit from the ingredient's last cost: last cost per base
 * unit × base units in the purchase unit, in whole minor units.
 */
export function suggestedUnitPrice(ingredient: Ingredient | undefined, purchaseUnitId: string): number {
  const cost = ingredient?.stock?.last_unit_cost ?? "0";
  const unit = ingredient?.purchase_units.find((u) => u.id === purchaseUnitId);
  return lineCostMinor(unit ? unit.base_quantity : "1", "1", cost);
}

export function isPositiveQuantity(text: string): boolean {
  return isDecimal(text) && toScaled(text, 4) > BigInt(0);
}

export type ReceiveLineDraft = {
  orderLineId: string;
  ingredientId: string;
  purchaseUnitId: string | null;
  include: boolean;
  quantity: string;
  unitPrice: string;
  orderedPriceMinor: number;
};

/** True when a receipt line's price differs from what the PO said (a J-07 price change). */
export function priceChanged(line: ReceiveLineDraft, parsedPriceMinor: number | null): boolean {
  return parsedPriceMinor !== null && parsedPriceMinor !== line.orderedPriceMinor;
}
