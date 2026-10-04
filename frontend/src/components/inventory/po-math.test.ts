import { describe, expect, it } from "vitest";

import type { Ingredient, PurchaseOrder } from "@/lib/api/inventory";

import { lineTotalMinor, orderTotalMinor, priceChanged, remainingQuantity, suggestedUnitPrice } from "./po-math";

const line = (quantity: string, received: string, price: number): PurchaseOrder["lines"][number] => ({
  id: "l",
  ingredient_id: "i",
  ingredient_name: "Bun",
  purchase_unit_id: null,
  unit_name: "each",
  quantity,
  unit_price: { amount: price, currency: "USD" },
  received_quantity: received,
});

describe("purchase order math (INV-04)", () => {
  it("totals lines exactly with half-up rounding", () => {
    expect(lineTotalMinor("48.0000", 40)).toBe(1920);
    expect(lineTotalMinor("1.5", 333)).toBe(500); // 499.5 → 500
    expect(lineTotalMinor("abc", 100)).toBe(0);
    expect(orderTotalMinor({ lines: [line("48", "0", 40), line("2.5", "0", 1000)] })).toBe(4420);
  });

  it("shows what is still to receive, never negative (over-delivery)", () => {
    expect(remainingQuantity(line("48.0000", "12.0000", 40))).toBe("36");
    expect(remainingQuantity(line("10", "12", 40))).toBe("0");
  });

  it("suggests a price per purchase unit from the last cost", () => {
    const ingredient = {
      purchase_units: [{ id: "case", name: "1 kg", base_quantity: "1000.0000", supplier_id: null }],
      stock: { last_unit_cost: "1.600000" },
    } as unknown as Ingredient;
    expect(suggestedUnitPrice(ingredient, "case")).toBe(1600);
    expect(suggestedUnitPrice(ingredient, "")).toBe(2);
    expect(suggestedUnitPrice(undefined, "")).toBe(0);
  });

  it("detects a price change against the PO (J-07)", () => {
    const draft = {
      orderLineId: "l",
      ingredientId: "i",
      purchaseUnitId: null,
      include: true,
      quantity: "1",
      unitPrice: "0.45",
      orderedPriceMinor: 40,
    };
    expect(priceChanged(draft, 45)).toBe(true);
    expect(priceChanged(draft, 40)).toBe(false);
    expect(priceChanged(draft, null)).toBe(false);
  });
});
