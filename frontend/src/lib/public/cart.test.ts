import { describe, expect, it } from "vitest";

import type { MenuGroup, MenuItem } from "@/lib/api/public";

import {
  addLine,
  cartCount,
  cartTotal,
  lineTotal,
  selectionIsValid,
  setQuantity,
  toCartRequest,
  unitPrice,
  type CartLine,
} from "./cart";

const usd = (amount: number) => ({ amount, currency: "USD" });

const sauce: MenuGroup = {
  id: "g-sauce",
  name: "Sauce",
  min_select: 1,
  max_select: 1,
  options: [
    { id: "o-bbq", name: "BBQ", price_delta: usd(0), child_group_ids: [] },
    { id: "o-truffle", name: "Truffle", price_delta: usd(250), child_group_ids: [] },
  ],
};

const burger: MenuItem = {
  id: "i-burger",
  category_id: "c1",
  name: "Burger",
  description: "",
  price: usd(1500),
  available: true,
  allergens: [],
  dietary_tags: [],
  image_url: "",
  modifier_group_ids: ["g-sauce"],
};

const fries: MenuItem = { ...burger, id: "i-fries", name: "Fries", price: usd(600), modifier_group_ids: [] };

const line = (over: Partial<CartLine> = {}): CartLine => ({
  key: "k1",
  item: burger,
  quantity: 1,
  selection: { "g-sauce": ["o-truffle"] },
  notes: "",
  allergy: "",
  ...over,
});

describe("cart math (integer minor units)", () => {
  it("adds option price deltas to the unit price", () => {
    expect(unitPrice(burger, [sauce], { "g-sauce": ["o-truffle"] })).toBe(1750);
    expect(unitPrice(burger, [sauce], { "g-sauce": ["o-bbq"] })).toBe(1500);
    expect(unitPrice(fries, [], {})).toBe(600);
  });

  it("totals quantity times unit price across lines", () => {
    const lines = [line({ quantity: 2 }), line({ key: "k2", item: fries, selection: {}, quantity: 3 })];
    expect(lineTotal(lines[0]!, [sauce])).toBe(3500);
    expect(cartTotal(lines, [sauce])).toBe(3500 + 1800);
    expect(cartCount(lines)).toBe(5);
    expect(cartTotal([], [sauce])).toBe(0);
  });
});

describe("modifier validation", () => {
  it("requires the minimum picks of every group", () => {
    expect(selectionIsValid(burger, [sauce], {})).toBe(false);
    expect(selectionIsValid(burger, [sauce], { "g-sauce": ["o-bbq"] })).toBe(true);
    expect(selectionIsValid(fries, [], {})).toBe(true);
  });
});

describe("addLine / setQuantity", () => {
  it("merges identical lines and keeps different options apart", () => {
    const merged = addLine([line()], line({ key: "k9", quantity: 2 }));
    expect(merged).toHaveLength(1);
    expect(merged[0]!.quantity).toBe(3);
    const other = addLine(merged, line({ key: "k10", selection: { "g-sauce": ["o-bbq"] } }));
    expect(other).toHaveLength(2);
    const noted = addLine(merged, line({ key: "k11", allergy: "no nuts" }));
    expect(noted).toHaveLength(2);
  });

  it("caps a line at 20 and removes it at zero", () => {
    expect(addLine([line({ quantity: 19 })], line({ key: "x", quantity: 5 }))[0]!.quantity).toBe(20);
    expect(setQuantity([line()], "k1", 0)).toEqual([]);
    expect(setQuantity([line()], "k1", 99)[0]!.quantity).toBe(20);
  });
});

describe("toCartRequest", () => {
  it("sends ids, picks and notes but never a price", () => {
    const body = toCartRequest([line({ quantity: 2, notes: " well done " })], [sauce], "cid-1", " hello ");
    expect(body).toEqual({
      client_id: "cid-1",
      note: "hello",
      items: [
        {
          item_id: "i-burger",
          quantity: 2,
          modifiers: [{ option_id: "o-truffle" }],
          notes: "well done",
          allergy: "",
        },
      ],
    });
    expect(JSON.stringify(body)).not.toContain("price");
  });
});
