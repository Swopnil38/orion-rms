/** Pure money rules for paying at the table (FOH-06). Integer minor units only; the server re-checks every amount. */

export interface PayChoice {
  mode: "all" | "split";
  /** Number of even shares when splitting (2..20). */
  ways: number;
  /** Index into the check's tip options, or null for no tip. */
  tipIndex: number | null;
}

export const MIN_WAYS = 2;
export const MAX_WAYS = 20;

/**
 * What one even share of the balance costs. The server rounds the first shares up, so the
 * largest share is shown ("up to"): it never under-quotes what the guest will be asked for.
 */
export function evenShare(payableNow: number, ways: number): number {
  const n = Math.min(Math.max(Math.trunc(ways), MIN_WAYS), MAX_WAYS);
  return Math.ceil(payableNow / n);
}

/** The amount this payment covers before tip. */
export function paymentAmount(payableNow: number, choice: Pick<PayChoice, "mode" | "ways">): number {
  return choice.mode === "split" ? Math.min(evenShare(payableNow, choice.ways), payableNow) : payableNow;
}

/** A tip option's amount is for the whole check; a share of the bill carries the same share of the tip. */
export function tipForShare(wholeTip: number, share: number, payableNow: number): number {
  if (payableNow <= 0 || wholeTip <= 0) return 0;
  return Math.round((wholeTip * Math.min(share, payableNow)) / payableNow);
}

export function percentLabel(percentBp: number): string {
  const percent = percentBp / 100;
  return `${Number.isInteger(percent) ? percent : percent.toFixed(1)}%`;
}

/** Amount charged to the card: the share plus its tip. */
export function chargeTotal(amount: number, tip: number): number {
  return amount + tip;
}
