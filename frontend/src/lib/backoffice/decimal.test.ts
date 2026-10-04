import { describe, expect, it } from "vitest";

import {
  bpToPercentText,
  divRoundHalfUp,
  foodCostBp,
  formatBpPercent,
  formatMinorForInput,
  formatQuantity,
  formatUnitCost,
  fromScaled,
  isDecimal,
  lineCostMinor,
  parseMoneyInput,
  percentTextToBp,
  subtractDecimal,
  toScaled,
} from "./decimal";

describe("parseMoneyInput", () => {
  it("converts decimal text to integer minor units without floats", () => {
    expect(parseMoneyInput("12.50", "USD")).toBe(1250);
    expect(parseMoneyInput("12.5", "USD")).toBe(1250);
    expect(parseMoneyInput("12", "USD")).toBe(1200);
    expect(parseMoneyInput(" 0.07 ", "USD")).toBe(7);
    // 0.1 + 0.2 style float traps never happen: 19.99 is exactly 1999.
    expect(parseMoneyInput("19.99", "USD")).toBe(1999);
    expect(parseMoneyInput("1.005", "BHD")).toBe(1005);
    expect(parseMoneyInput("500", "JPY")).toBe(500);
  });

  it("rejects too many decimals, junk, empty and negatives unless allowed", () => {
    expect(parseMoneyInput("12.505", "USD")).toBeNull();
    expect(parseMoneyInput("1.5", "JPY")).toBeNull();
    expect(parseMoneyInput("abc", "USD")).toBeNull();
    expect(parseMoneyInput("", "USD")).toBeNull();
    expect(parseMoneyInput("1,50", "USD")).toBeNull();
    expect(parseMoneyInput("-1.25", "USD")).toBeNull();
    expect(parseMoneyInput("-1.25", "USD", { allowNegative: true })).toBe(-125);
  });

  it("round-trips with formatMinorForInput", () => {
    for (const amount of [0, 5, 99, 100, 1250, 123456, -75]) {
      expect(parseMoneyInput(formatMinorForInput(amount, "USD"), "USD", { allowNegative: true })).toBe(amount);
    }
    expect(formatMinorForInput(5, "USD")).toBe("0.05");
    expect(formatMinorForInput(-75, "USD")).toBe("-0.75");
    expect(formatMinorForInput(500, "JPY")).toBe("500");
  });
});

describe("percent ↔ basis points", () => {
  it("converts exactly", () => {
    expect(percentTextToBp("8.25")).toBe(825);
    expect(percentTextToBp("18")).toBe(1800);
    expect(percentTextToBp("8.255")).toBeNull();
    expect(bpToPercentText(825)).toBe("8.25");
  });
});

describe("scaled decimals", () => {
  it("parses and prints decimal strings", () => {
    expect(toScaled("1.5", 4)).toBe(BigInt(15000));
    expect(toScaled("-0.25", 2)).toBe(BigInt(-25));
    expect(fromScaled(BigInt(15000), 4)).toBe("1.5");
    expect(fromScaled(BigInt(5), 4)).toBe("0.0005");
    expect(fromScaled(BigInt(-25), 2)).toBe("-0.25");
  });

  it("rounds half up", () => {
    expect(divRoundHalfUp(BigInt(5), BigInt(2))).toBe(BigInt(3));
    expect(divRoundHalfUp(BigInt(7), BigInt(3))).toBe(BigInt(2));
    expect(divRoundHalfUp(BigInt(-5), BigInt(2))).toBe(BigInt(-3));
  });

  it("validates quantity text", () => {
    expect(isDecimal("12.3456")).toBe(true);
    expect(isDecimal("12.34567")).toBe(false);
    expect(isDecimal("-1")).toBe(false);
    expect(isDecimal("1e3")).toBe(false);
  });

  it("subtracts exactly and can clamp at zero", () => {
    expect(subtractDecimal("48.0000", "12.5")).toBe("35.5");
    expect(subtractDecimal("1", "3", { clamp: true })).toBe("0");
  });
});

describe("plate cost", () => {
  it("costs a line as quantity ÷ yield × unit cost, half-up (matches the server)", () => {
    // 150 g at 75% yield, 2¢/g → 400¢
    expect(lineCostMinor("150", "0.75", "2")).toBe(400);
    // 180 g at 0.9 yield, 1.6¢/g → 320¢
    expect(lineCostMinor("180", "0.9", "1.600000")).toBe(320);
    // 0.5 bird at 900¢ → 450¢
    expect(lineCostMinor("0.5", "1", "900")).toBe(450);
    // 1 × 0.5¢ rounds half up to 1¢
    expect(lineCostMinor("1", "1", "0.5")).toBe(1);
    expect(lineCostMinor("0", "1", "5")).toBe(0);
    expect(lineCostMinor("10", "0", "5")).toBe(0);
  });

  it("gives food cost as basis points of price", () => {
    expect(foodCostBp(400, 1600)).toBe(2500);
    expect(foodCostBp(1, 3)).toBe(3333);
    expect(foodCostBp(400, 0)).toBeNull();
  });
});

describe("display", () => {
  it("formats quantities and unit costs from decimal strings", () => {
    expect(formatQuantity("1000.0000", "en-US")).toBe("1,000");
    expect(formatQuantity("0.5000", "en-US")).toBe("0.5");
    expect(formatUnitCost("1.600000", "USD", "en-US")).toBe("$0.016");
    expect(formatUnitCost("900.000000", "USD", "en-US")).toBe("$9.00");
    expect(formatBpPercent(2500, "en-US")).toBe("25%");
    expect(formatBpPercent(825, "en-US")).toBe("8.25%");
    expect(formatBpPercent(3333, "en-US", 1)).toBe("33.3%");
  });
});
