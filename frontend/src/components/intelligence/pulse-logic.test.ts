import { describe, expect, it } from "vitest";

import { priceBounds, priceInBounds, parsePricePayload, riseBp } from "./logic";
import { averageRating, distributionBars, responseRatePercent } from "./pulse-logic";

describe("PULSE feedback summary (GST-05)", () => {
  it("lists five stars first and scales bars to the biggest bucket", () => {
    const bars = distributionBars({ "1": 0, "2": 1, "3": 1, "4": 2, "5": 4 });
    expect(bars.map((b) => b.rating)).toEqual([5, 4, 3, 2, 1]);
    expect(bars.map((b) => b.percent)).toEqual([100, 50, 25, 25, 0]);
  });

  it("treats missing buckets as zero and never divides by zero", () => {
    expect(distributionBars({}).every((b) => b.count === 0 && b.percent === 0)).toBe(true);
  });

  it("shows the average the API sends times 100, and the response rate", () => {
    expect(averageRating(437)).toBe(4.37);
    expect(responseRatePercent(6, 24)).toBe(25);
    expect(responseRatePercent(5, 0)).toBeNull();
    expect(responseRatePercent(9, 3)).toBe(100);
  });
});

describe("SAGE price suggestion bounds (MNU-06)", () => {
  it("allows only a rise of at most 8%, in whole minor units", () => {
    expect(priceBounds(1600)).toEqual({ low: 1601, high: 1728 });
    expect(priceBounds(999)).toEqual({ low: 1000, high: 1078 });
  });

  it("accepts the bounds themselves and nothing outside or unparsed", () => {
    expect(priceInBounds(1600, 1601)).toBe(true);
    expect(priceInBounds(1600, 1728)).toBe(true);
    expect(priceInBounds(1600, 1600)).toBe(false);
    expect(priceInBounds(1600, 1729)).toBe(false);
    expect(priceInBounds(1600, null)).toBe(false);
  });

  it("reports the rise in basis points, rounded down", () => {
    expect(riseBp(1600, 1700)).toBe(625);
    expect(riseBp(0, 100)).toBe(0);
  });

  it("only reads a price payload with whole-number prices", () => {
    expect(parsePricePayload({ item_id: "i", current_price: 1600, new_price: 1700 })).toEqual({
      item_id: "i",
      current_price: 1600,
      new_price: 1700,
    });
    expect(parsePricePayload({ item_id: "i", current_price: 16.5, new_price: 1700 })).toBeNull();
    expect(parsePricePayload({ current_price: 1600, new_price: 1700 })).toBeNull();
  });
});
