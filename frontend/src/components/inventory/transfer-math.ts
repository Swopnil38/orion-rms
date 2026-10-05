import { isDecimal, subtractDecimal, toScaled } from "@/lib/backoffice/decimal";

/** Received minus sent, exactly ("-2" is two short, "1.5" is over). Empty when not typed yet. */
export function lineVariance(sent: string, received: string): string | null {
  if (!isDecimal(received)) return null;
  return subtractDecimal(received, sent);
}

export function isShort(sent: string, received: string): boolean {
  const v = lineVariance(sent, received);
  return v !== null && toScaled(v, 4) < BigInt(0);
}

/** Every line needs a received quantity (0 if nothing came) before the check-in can be saved. */
export function receiveComplete(received: Record<string, string>, lineIds: readonly string[]): boolean {
  return lineIds.every((id) => isDecimal(received[id] ?? ""));
}

/** Lines whose received quantity differs from what was sent. */
export function varianceLineCount(
  lines: readonly { id: string; quantity: string }[],
  received: Record<string, string>,
): number {
  return lines.filter((l) => {
    const v = lineVariance(l.quantity, received[l.id] ?? "");
    return v !== null && toScaled(v, 4) !== BigInt(0);
  }).length;
}

export interface DraftLine {
  ingredientId: string;
  quantity: string;
}

/** Lines ready to send to the server: a chosen ingredient and a quantity above zero. */
export function validDraftLines(lines: readonly DraftLine[]): DraftLine[] {
  return lines.filter((l) => l.ingredientId !== "" && isDecimal(l.quantity) && toScaled(l.quantity, 4) > BigInt(0));
}

/** True when the same ingredient is on two lines (the server wants one line per ingredient). */
export function hasDuplicateIngredient(lines: readonly DraftLine[]): boolean {
  const ids = lines.map((l) => l.ingredientId).filter(Boolean);
  return new Set(ids).size !== ids.length;
}

/** True when a checked-in transfer differs from what was sent on any line. */
export function hasVariance(lines: readonly { received_quantity: string | null; variance: string }[]): boolean {
  return lines.some(
    (l) =>
      l.received_quantity !== null &&
      isDecimal(l.variance, { allowNegative: true }) &&
      toScaled(l.variance, 4) !== BigInt(0),
  );
}
