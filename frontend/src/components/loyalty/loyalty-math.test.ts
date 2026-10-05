import { describe, expect, it } from "vitest";

import { multiplierBp, multiplierText } from "./loyalty-math";
import { parseSettingNumber } from "./settings-card";

describe("earn multiplier (GST-03 tiers)", () => {
  it("converts to basis points without floats", () => {
    expect(multiplierBp("1")).toBe(10_000);
    expect(multiplierBp("1.5")).toBe(15_000);
    expect(multiplierBp("1.25x")).toBe(12_500);
    expect(multiplierBp("10")).toBe(100_000);
  });

  it("rejects anything below 1x, above 10x or not a number", () => {
    for (const bad of ["0.9", "10.01", "", "abc", "-1", "1.23456"]) expect(multiplierBp(bad)).toBeNull();
  });

  it("round-trips for editing", () => {
    expect(multiplierText(15_000)).toBe("1.5");
    expect(multiplierText(10_000)).toBe("1");
    expect(multiplierBp(multiplierText(12_500))).toBe(12_500);
  });
});

describe("program settings numbers", () => {
  it("accepts whole numbers inside each field's range", () => {
    expect(parseSettingNumber("points_per_unit", "0")).toBe(0);
    expect(parseSettingNumber("points_per_unit", "100")).toBe(100);
    expect(parseSettingNumber("quiet_hours_start", "23")).toBe(23);
    expect(parseSettingNumber("low_score_threshold", "4")).toBe(4);
    expect(parseSettingNumber("feedback_delay_minutes", "10080")).toBe(10_080);
  });

  it("rejects out-of-range and non-whole values", () => {
    expect(parseSettingNumber("points_per_unit", "101")).toBeNull();
    expect(parseSettingNumber("quiet_hours_end", "24")).toBeNull();
    expect(parseSettingNumber("low_score_threshold", "0")).toBeNull();
    expect(parseSettingNumber("low_score_threshold", "5")).toBeNull();
    expect(parseSettingNumber("points_per_unit", "1.5")).toBeNull();
    expect(parseSettingNumber("points_per_unit", "")).toBeNull();
  });
});
