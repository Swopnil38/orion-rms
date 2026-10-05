import { describe, expect, it } from "vitest";

import {
  hasDuplicateIngredient,
  hasVariance,
  isShort,
  lineVariance,
  receiveComplete,
  validDraftLines,
  varianceLineCount,
} from "./transfer-math";

describe("transfer receiving (INV-07)", () => {
  it("computes shortfall and overage exactly", () => {
    expect(lineVariance("10", "8")).toBe("-2");
    expect(lineVariance("10.5000", "10.5")).toBe("0");
    expect(lineVariance("0.3", "0.1")).toBe("-0.2");
    expect(lineVariance("10", "12.25")).toBe("2.25");
    expect(lineVariance("10", "")).toBeNull();
    expect(lineVariance("10", "abc")).toBeNull();
  });

  it("marks only shortfalls as short", () => {
    expect(isShort("10", "9.9999")).toBe(true);
    expect(isShort("10", "10")).toBe(false);
    expect(isShort("10", "11")).toBe(false);
    expect(isShort("10", "0")).toBe(true);
  });

  it("needs a quantity on every line, zero included", () => {
    expect(receiveComplete({ a: "0", b: "3" }, ["a", "b"])).toBe(true);
    expect(receiveComplete({ a: "0" }, ["a", "b"])).toBe(false);
    expect(receiveComplete({ a: "", b: "3" }, ["a", "b"])).toBe(false);
  });

  it("counts lines that differ from what was sent", () => {
    const lines = [
      { id: "a", quantity: "10" },
      { id: "b", quantity: "5" },
    ];
    expect(varianceLineCount(lines, { a: "10", b: "4" })).toBe(1);
    expect(varianceLineCount(lines, { a: "10", b: "5" })).toBe(0);
  });
});

describe("transfer draft lines", () => {
  it("keeps lines with an ingredient and a positive quantity", () => {
    const lines = [
      { ingredientId: "x", quantity: "2.5" },
      { ingredientId: "", quantity: "1" },
      { ingredientId: "y", quantity: "0" },
      { ingredientId: "z", quantity: "-1" },
      { ingredientId: "w", quantity: "" },
    ];
    expect(validDraftLines(lines)).toEqual([{ ingredientId: "x", quantity: "2.5" }]);
  });

  it("detects the same ingredient twice", () => {
    expect(
      hasDuplicateIngredient([
        { ingredientId: "x", quantity: "1" },
        { ingredientId: "x", quantity: "2" },
      ]),
    ).toBe(true);
    expect(
      hasDuplicateIngredient([
        { ingredientId: "x", quantity: "1" },
        { ingredientId: "", quantity: "2" },
      ]),
    ).toBe(false);
  });
});

describe("transfer variance flag", () => {
  it("flags a received transfer with any difference", () => {
    expect(hasVariance([{ received_quantity: "8", variance: "-2.0000" }])).toBe(true);
    expect(hasVariance([{ received_quantity: "10", variance: "0.0000" }])).toBe(false);
    expect(hasVariance([{ received_quantity: null, variance: "0" }])).toBe(false);
  });
});
