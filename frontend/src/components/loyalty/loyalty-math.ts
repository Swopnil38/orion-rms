import { formatScaled, parseScaled } from "@/components/staff/money-input";

/** Earn multipliers travel as basis points: 10000 is 1x, 15000 is 1.5x, 100000 is 10x. */
const MIN_BP = 10_000;
const MAX_BP = 100_000;

/** "1.5" becomes 15000 by string arithmetic; null when it is not a multiplier from 1x to 10x. */
export function multiplierBp(text: string): number | null {
  const bp = parseScaled(text.replace(/x$/i, ""), 4);
  return bp !== null && bp >= MIN_BP && bp <= MAX_BP ? bp : null;
}

/** 15000 becomes "1.5". */
export function multiplierText(bp: number): string {
  return formatScaled(bp, 4);
}
