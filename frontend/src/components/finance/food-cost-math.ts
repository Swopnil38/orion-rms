import type { FoodCostLine } from "@/lib/api/finance";

export interface CategoryRow {
  category: string;
  theoretical: number;
  actual: number;
  variance: number;
  waste: number;
  countAdjustment: number;
  ingredients: number;
}

/** "other" for an ingredient the viewer cannot look up (no inventory access). */
export const UNKNOWN_CATEGORY = "other";

/**
 * Sums the report's lines by ingredient category (FIN-04). Costs are integer minor units, so the
 * totals are exact. Biggest overspend first so the problem category leads.
 */
export function groupByCategory(
  lines: readonly FoodCostLine[],
  categoryOf: (ingredientId: string) => string | undefined,
) {
  const rows = new Map<string, CategoryRow>();
  for (const line of lines) {
    const category = categoryOf(line.ingredient_id) ?? UNKNOWN_CATEGORY;
    const row = rows.get(category) ?? {
      category,
      theoretical: 0,
      actual: 0,
      variance: 0,
      waste: 0,
      countAdjustment: 0,
      ingredients: 0,
    };
    row.theoretical += line.theoretical_cost.amount;
    row.actual += line.actual_cost.amount;
    row.variance += line.variance_cost.amount;
    row.waste += line.waste_cost.amount;
    row.countAdjustment += line.count_adjustment_cost.amount;
    row.ingredients += 1;
    rows.set(category, row);
  }
  return [...rows.values()].sort((a, b) => b.variance - a.variance || a.category.localeCompare(b.category));
}

/** A cost as a share of net sales in basis points, rounded half up; null without sales. */
export function percentOfSalesBp(cost: number, netSales: number): number | null {
  if (netSales <= 0) return null;
  return Math.floor((cost * 10_000 * 2 + netSales) / (netSales * 2));
}
