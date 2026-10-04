import { describe, expect, it } from "vitest";

import { barPercent, compare } from "./compare";

describe("compare (FIN-02 today vs same time last week)", () => {
  it("shows a relative change and colours it by whether up is good", () => {
    expect(compare(1200, 1000, "higher-better")).toEqual({ percent: 20, direction: "up", tone: "success" });
    expect(compare(800, 1000, "higher-better")).toEqual({ percent: -20, direction: "down", tone: "danger" });
    // Slower tickets and higher labor % are bad news.
    expect(compare(14, 10, "lower-better")).toEqual({ percent: 40, direction: "up", tone: "danger" });
    expect(compare(2800, 3000, "lower-better").tone).toBe("success");
    expect(compare(5, 3, "neutral").tone).toBe("neutral");
  });

  it("has no percentage without a baseline, and treats unknowns as no change", () => {
    expect(compare(500, 0, "higher-better")).toEqual({ percent: null, direction: "up", tone: "success" });
    expect(compare(0, 0, "higher-better")).toEqual({ percent: null, direction: "flat", tone: "neutral" });
    expect(compare(null, 10, "lower-better")).toEqual({ percent: null, direction: "flat", tone: "neutral" });
    expect(compare(12, null, "lower-better").percent).toBeNull();
  });

  it("rounds to whole percent", () => {
    expect(compare(1001, 3000, "higher-better").percent).toBe(-67);
  });
});

describe("barPercent", () => {
  it("scales to the largest value with a visible minimum", () => {
    expect(barPercent(50, 100)).toBe(50);
    expect(barPercent(1, 1000)).toBe(2);
    expect(barPercent(0, 100)).toBe(0);
    expect(barPercent(5, 0)).toBe(0);
  });
});
