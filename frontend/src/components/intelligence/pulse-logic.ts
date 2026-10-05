export interface DistributionBar {
  rating: number;
  count: number;
  /** 0..100, the bar's share of the biggest bucket so the shape reads at a glance. */
  percent: number;
}

/** Five buckets (5 stars first) from the API's `{ "1": n, ... }` map; missing buckets count as zero. */
export function distributionBars(distribution: Record<string, number>): DistributionBar[] {
  const counts = [5, 4, 3, 2, 1].map((rating) => ({ rating, count: Math.max(0, distribution[String(rating)] ?? 0) }));
  const biggest = Math.max(1, ...counts.map((c) => c.count));
  return counts.map((c) => ({ ...c, percent: Math.round((c.count * 100) / biggest) }));
}

/** Average rating for display: the API sends it times 100 (437 means 4.37). */
export function averageRating(x100: number): number {
  return Math.round(x100) / 100;
}

/** Share of sent surveys that were answered, as a whole percent; null when nothing was sent. */
export function responseRatePercent(responses: number, sent: number): number | null {
  if (sent <= 0) return null;
  return Math.min(100, Math.round((responses * 100) / sent));
}
