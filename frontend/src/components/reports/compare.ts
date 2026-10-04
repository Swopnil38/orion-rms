/** Which way is good for a metric: more sales is good, slower tickets or higher labor % is not. */
export type Polarity = "higher-better" | "lower-better" | "neutral";
export type Tone = "success" | "danger" | "neutral";

export interface Delta {
  /** Relative change in whole percent (rounded), or null when there is nothing to compare to. */
  percent: number | null;
  direction: "up" | "down" | "flat";
  tone: Tone;
}

/**
 * Today vs the same time last week (FIN-02). Percent is relative to last week; with no
 * baseline (zero or unknown) there is no percentage, only a direction.
 */
export function compare(today: number | null, lastWeek: number | null, polarity: Polarity): Delta {
  if (today == null || lastWeek == null) return { percent: null, direction: "flat", tone: "neutral" };
  const direction = today > lastWeek ? "up" : today < lastWeek ? "down" : "flat";
  const percent = lastWeek === 0 ? null : Math.round(((today - lastWeek) / Math.abs(lastWeek)) * 100);
  let tone: Tone = "neutral";
  if (direction !== "flat" && polarity !== "neutral") {
    const better = (direction === "up") === (polarity === "higher-better");
    tone = better ? "success" : "danger";
  }
  return { percent, direction, tone };
}

/** Bar length for an item relative to the largest, in whole percent (minimum 2 so it shows). */
export function barPercent(value: number, max: number): number {
  if (max <= 0 || value <= 0) return 0;
  return Math.max(2, Math.round((value / max) * 100));
}
