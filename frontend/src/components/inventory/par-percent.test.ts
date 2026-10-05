import { describe, expect, it } from "vitest";

import { parPercent } from "./par-percent";

describe("parPercent", () => {
  it("is a whole percent of par", () => {
    expect(parPercent("5000", "6000")).toBe(83);
    expect(parPercent("0", "6000")).toBe(0);
  });
  it("caps at 100 when over par", () => {
    expect(parPercent("9000.5", "6000")).toBe(100);
  });
  it("handles long decimals without floats", () => {
    expect(parPercent("1.500000000001", "3.000000000000")).toBe(50);
  });
  it("is null without a usable par level or with bad input", () => {
    expect(parPercent("10", "0")).toBeNull();
    expect(parPercent("10", "")).toBeNull();
    expect(parPercent("abc", "5")).toBeNull();
  });
});
