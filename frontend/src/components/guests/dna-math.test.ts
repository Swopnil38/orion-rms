import { describe, expect, it } from "vitest";

import { canAfford, parsePointsAdjustment, tierProgressPercent, visitRhythm } from "./dna-math";

describe("visitRhythm (GST-02)", () => {
  it("says 'every N days' for regulars and a monthly count for rarer guests", () => {
    expect(visitRhythm(9.4, 3)).toEqual({ kind: "days", days: 9 });
    expect(visitRhythm(120, 0.25)).toEqual({ kind: "monthly", perMonth: 0.3 });
  });

  it("has no rhythm without a pattern", () => {
    expect(visitRhythm(null, 0)).toEqual({ kind: "none" });
    expect(visitRhythm(0, 0)).toEqual({ kind: "none" });
  });
});

describe("tier progress (GST-03)", () => {
  it("is the share of the way to the next tier", () => {
    expect(tierProgressPercent(600, 400)).toBe(60);
    expect(tierProgressPercent(0, 500)).toBe(0);
  });

  it("is null at the top tier and never leaves 0 to 100", () => {
    expect(tierProgressPercent(5000, null)).toBeNull();
    expect(tierProgressPercent(10, 0)).toBe(100);
    expect(tierProgressPercent(0, 0)).toBe(0);
  });
});

describe("rewards and adjustments", () => {
  it("affords a reward at exactly its cost, not below", () => {
    expect(canAfford(250, 250)).toBe(true);
    expect(canAfford(249, 250)).toBe(false);
  });

  it("parses whole, non-zero point adjustments with an optional sign", () => {
    expect(parsePointsAdjustment("50")).toBe(50);
    expect(parsePointsAdjustment("+50")).toBe(50);
    expect(parsePointsAdjustment(" -120 ")).toBe(-120);
    for (const bad of ["", "0", "1.5", "abc", "12345678", "--5"]) expect(parsePointsAdjustment(bad)).toBeNull();
  });
});
