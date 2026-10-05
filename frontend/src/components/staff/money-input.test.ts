import { describe, expect, it } from "vitest";

import { formatMinorForInput, formatScaled, parseMoneyInput, parseScaled } from "./money-input";

describe("parseMoneyInput", () => {
  it("turns typed amounts into integer minor units without floats", () => {
    expect(parseMoneyInput("12", "USD")).toBe(1200);
    expect(parseMoneyInput("12.5", "USD")).toBe(1250);
    expect(parseMoneyInput("12.50", "USD")).toBe(1250);
    expect(parseMoneyInput("0.29", "USD")).toBe(29); // 0.29 * 100 is 28.999… as a float
    expect(parseMoneyInput("1,234.07", "USD")).toBe(123407);
    expect(parseMoneyInput(" 42000 ", "USD")).toBe(4200000);
    expect(parseMoneyInput("0", "USD")).toBe(0);
    expect(parseMoneyInput("12.", "USD")).toBe(1200);
  });

  it("respects the currency's minor units", () => {
    expect(parseMoneyInput("1500", "JPY")).toBe(1500);
    expect(parseMoneyInput("15.5", "JPY")).toBeNull();
    expect(parseMoneyInput("1.234", "KWD")).toBe(1234);
  });

  it("rejects anything that is not a plain non-negative amount", () => {
    for (const bad of ["", "abc", "-5", "1.234", "1e3", "12.3.4", "$12"]) {
      expect(parseMoneyInput(bad, "USD")).toBeNull();
    }
  });
});

describe("parseScaled", () => {
  it("scales decimals to integers, e.g. an overtime multiplier to basis points", () => {
    expect(parseScaled("1.5", 4)).toBe(15000);
    expect(parseScaled("2", 4)).toBe(20000);
    expect(parseScaled("1.0001", 4)).toBe(10001);
    expect(parseScaled("1.00001", 4)).toBeNull();
  });

  it("formats back without trailing zeros", () => {
    expect(formatScaled(15000, 4)).toBe("1.5");
    expect(formatScaled(20000, 4)).toBe("2");
    expect(formatScaled(10001, 4)).toBe("1.0001");
    expect(parseScaled(formatScaled(12500, 4), 4)).toBe(12500);
  });
});

describe("formatMinorForInput", () => {
  it("formats minor units as an editable decimal", () => {
    expect(formatMinorForInput(1250, "USD")).toBe("12.50");
    expect(formatMinorForInput(5, "USD")).toBe("0.05");
    expect(formatMinorForInput(0, "USD")).toBe("0.00");
    expect(formatMinorForInput(1500, "JPY")).toBe("1500");
  });

  it("round-trips through parseMoneyInput", () => {
    for (const amount of [0, 1, 99, 100, 4200000]) {
      expect(parseMoneyInput(formatMinorForInput(amount, "USD"), "USD")).toBe(amount);
    }
  });
});
