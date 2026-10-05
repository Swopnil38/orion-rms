/** A stable colour per menu category (by its position in the catalog), used as a strip on rail buttons and item tiles. */
const STRIPES = ["bg-chart-2", "bg-chart-3", "bg-chart-4", "bg-chart-5", "bg-chart-6", "bg-chart-1"] as const;

export function categoryStripe(index: number): string {
  return STRIPES[(index < 0 ? 0 : index) % STRIPES.length]!;
}
