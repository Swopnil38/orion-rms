import { describe, expect, it } from "vitest";

import { scatterScales } from "./scatter-scale";

const layout = { width: 1000, height: 400, pad: { left: 20, right: 20, top: 20, bottom: 20 } };
const points = [
  { mixBp: 1200, margin: 1500 },
  { mixBp: 300, margin: 400 },
];

describe("scatterScales", () => {
  it("keeps every point and both thresholds inside the plot area", () => {
    const { sx, sy } = scatterScales(points, 800, 1000, layout);
    for (const v of [...points.map((p) => p.mixBp), 800]) {
      expect(sx(v)).toBeGreaterThanOrEqual(20);
      expect(sx(v)).toBeLessThanOrEqual(980);
    }
    for (const v of [...points.map((p) => p.margin), 1000]) {
      expect(sy(v)).toBeGreaterThanOrEqual(20);
      expect(sy(v)).toBeLessThanOrEqual(380);
    }
  });
  it("puts higher popularity to the right and higher margin higher up", () => {
    const { sx, sy } = scatterScales(points, 800, 1000, layout);
    expect(sx(1200)).toBeGreaterThan(sx(300));
    expect(sy(1500)).toBeLessThan(sy(400));
  });
  it("places the thresholds so each quadrant is reachable", () => {
    const { sx, sy } = scatterScales(points, 800, 1000, layout);
    expect(sx(300)).toBeLessThan(sx(800));
    expect(sx(1200)).toBeGreaterThan(sx(800));
    expect(sy(1500)).toBeLessThan(sy(1000));
    expect(sy(400)).toBeGreaterThan(sy(1000));
  });
  it("does not divide by zero with no data", () => {
    const { sx, sy } = scatterScales([], 0, 0, layout);
    expect(Number.isFinite(sx(0))).toBe(true);
    expect(Number.isFinite(sy(0))).toBe(true);
  });
});
