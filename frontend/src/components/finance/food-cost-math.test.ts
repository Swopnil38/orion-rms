import { describe, expect, it } from "vitest";

import type { FoodCostLine } from "@/lib/api/finance";

import { groupByCategory, percentOfSalesBp } from "./food-cost-math";

const m = (amount: number) => ({ amount, currency: "USD" });
const line = (id: string, theoretical: number, actual: number): FoodCostLine => ({
  ingredient_id: id,
  ingredient_name: id,
  base_unit: "g",
  theoretical_quantity: "0",
  actual_quantity: "0",
  variance_quantity: "0",
  waste_quantity: "0",
  count_adjustment_quantity: "0",
  theoretical_cost: m(theoretical),
  actual_cost: m(actual),
  variance_cost: m(actual - theoretical),
  waste_cost: m(0),
  count_adjustment_cost: m(0),
});

describe("food cost by category (FIN-04)", () => {
  const cats: Record<string, string> = { beef: "protein", fish: "protein", lettuce: "produce" };

  it("sums costs per category and puts the biggest overspend first", () => {
    const rows = groupByCategory(
      [line("beef", 1000, 1300), line("fish", 500, 450), line("lettuce", 200, 400)],
      (id) => cats[id],
    );
    expect(rows.map((r) => r.category)).toEqual(["protein", "produce"]);
    expect(rows[0]).toMatchObject({ theoretical: 1500, actual: 1750, variance: 250, ingredients: 2 });
  });

  it("files unknown ingredients under other", () => {
    expect(groupByCategory([line("mystery", 10, 10)], () => undefined)[0].category).toBe("other");
  });
});

describe("percent of sales", () => {
  it("is basis points rounded half up", () => {
    expect(percentOfSalesBp(2500, 10000)).toBe(2500);
    expect(percentOfSalesBp(1, 3)).toBe(3333);
    expect(percentOfSalesBp(2, 3)).toBe(6667);
    expect(percentOfSalesBp(10, 0)).toBeNull();
  });
});
