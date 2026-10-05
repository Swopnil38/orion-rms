import type { MatrixRow, Quadrant } from "@/lib/api/sage";

export const QUADRANTS: readonly Quadrant[] = ["star", "plowhorse", "puzzle", "dog"];

export function isQuadrant(value: string): value is Quadrant {
  return (QUADRANTS as readonly string[]).includes(value);
}

/** Rows by quadrant, best contributors first (total margin, then units). Rows without a quadrant are dropped. */
export function groupByQuadrant(rows: readonly MatrixRow[]): Record<Quadrant, MatrixRow[]> {
  const groups: Record<Quadrant, MatrixRow[]> = { star: [], plowhorse: [], puzzle: [], dog: [] };
  for (const row of rows) {
    if (isQuadrant(row.quadrant)) groups[row.quadrant].push(row);
  }
  for (const key of QUADRANTS) {
    groups[key].sort((a, b) => b.margin_total.amount - a.margin_total.amount || b.units - a.units);
  }
  return groups;
}

/** Total margin of a group in minor units (the sum the quadrant card shows). */
export function totalMargin(rows: readonly MatrixRow[]): number {
  return rows.reduce((sum, r) => sum + r.margin_total.amount, 0);
}

const ACTIONS = { star: "protect", plowhorse: "reprice", puzzle: "promote", dog: "rework" } as const;

/** What a person can do about an item in this quadrant, as an i18n key under `menuEngineering.action`. */
export function suggestedAction(quadrant: Quadrant): (typeof ACTIONS)[Quadrant] {
  return ACTIONS[quadrant];
}
