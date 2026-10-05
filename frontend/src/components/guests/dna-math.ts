export type Rhythm = { kind: "none" } | { kind: "days"; days: number } | { kind: "monthly"; perMonth: number };

/**
 * How often a guest comes in, in the plainest terms: "every 9 days" for regulars, a monthly count
 * when visits are rarer or there is only one gap, nothing when there is no pattern yet.
 */
export function visitRhythm(averageDaysBetween: number | null, visitsPerMonth: number): Rhythm {
  if (averageDaysBetween !== null && averageDaysBetween > 0 && averageDaysBetween <= 60) {
    return { kind: "days", days: Math.round(averageDaysBetween) };
  }
  if (visitsPerMonth > 0) return { kind: "monthly", perMonth: Math.round(visitsPerMonth * 10) / 10 };
  return { kind: "none" };
}

/** Share of the way to the next tier, 0..100, from lifetime points. Null when already at the top. */
export function tierProgressPercent(lifetime: number, toNext: number | null): number | null {
  if (toNext === null) return null;
  const target = lifetime + toNext;
  if (target <= 0) return 0;
  return Math.max(0, Math.min(100, Math.floor((lifetime * 100) / target)));
}

/** Whether a balance covers a reward; the server still has the last word. */
export function canAfford(balance: number, cost: number): boolean {
  return balance >= cost;
}

/** A points adjustment typed by a manager: a whole, non-zero number (negative removes points). */
export function parsePointsAdjustment(text: string): number | null {
  const trimmed = text.trim();
  if (!/^[+-]?\d{1,7}$/.test(trimmed)) return null;
  const value = Number(trimmed);
  return value === 0 ? null : value;
}
