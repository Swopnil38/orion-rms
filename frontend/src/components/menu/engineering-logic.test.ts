import { describe, expect, it } from "vitest";

import type { MatrixRow } from "@/lib/api/sage";

import { groupByQuadrant, suggestedAction, totalMargin } from "./engineering-logic";

const row = (over: Partial<MatrixRow> & { name: string }): MatrixRow => ({
  item_id: over.name,
  category: "Mains",
  units: 10,
  price: { amount: 1600, currency: "USD" },
  plate_cost: { amount: 500, currency: "USD" },
  margin: { amount: 1100, currency: "USD" },
  margin_total: { amount: 11_000, currency: "USD" },
  food_cost_bp: 3125,
  mix_bp: 500,
  quadrant: "star",
  hint: "",
  ...over,
});

describe("menu engineering matrix (MNU-06, J-13)", () => {
  it("groups items by quadrant, biggest total margin first, ties by units", () => {
    const groups = groupByQuadrant([
      row({ name: "A", margin_total: { amount: 100, currency: "USD" }, units: 1 }),
      row({ name: "B", margin_total: { amount: 900, currency: "USD" }, units: 1 }),
      row({ name: "C", margin_total: { amount: 900, currency: "USD" }, units: 9 }),
      row({ name: "D", quadrant: "dog" }),
    ]);
    expect(groups.star.map((r) => r.name)).toEqual(["C", "B", "A"]);
    expect(groups.dog.map((r) => r.name)).toEqual(["D"]);
    expect(groups.plowhorse).toEqual([]);
  });

  it("drops rows the server could not place", () => {
    const groups = groupByQuadrant([row({ name: "X", quadrant: "" })]);
    expect(Object.values(groups).flat()).toEqual([]);
  });

  it("sums margin in minor units", () => {
    expect(totalMargin([row({ name: "A" }), row({ name: "B", margin_total: { amount: 250, currency: "USD" } })])).toBe(
      11_250,
    );
    expect(totalMargin([])).toBe(0);
  });

  it("maps each quadrant to the action the PRD names", () => {
    expect(suggestedAction("star")).toBe("protect");
    expect(suggestedAction("plowhorse")).toBe("reprice");
    expect(suggestedAction("puzzle")).toBe("promote");
    expect(suggestedAction("dog")).toBe("rework");
  });
});
