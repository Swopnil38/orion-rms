import { isDecimal, toScaled } from "@/lib/backoffice/decimal";

/** Decimal strings from the API can carry many fraction digits (unit costs, ledger quantities). */
export const WIDE_DECIMAL = { maxFractionDigits: 12 };

/** On hand as a whole percent of par (exact integer maths), capped at 100; null without a usable par level. */
export function parPercent(onHand: string, par: string): number | null {
  if (!isDecimal(onHand, WIDE_DECIMAL) || !isDecimal(par, WIDE_DECIMAL)) return null;
  const parScaled = toScaled(par, 6);
  if (parScaled <= BigInt(0)) return null;
  const pct = Number((toScaled(onHand, 6) * BigInt(100)) / parScaled);
  return Math.min(100, pct);
}
