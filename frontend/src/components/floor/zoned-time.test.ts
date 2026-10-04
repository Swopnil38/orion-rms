import { describe, expect, it } from "vitest";

import { isoToZoned, minutesSince, nextQuarterHour, todayIn, zonedToIso } from "./zoned-time";

describe("zoned time", () => {
  it("converts a New York wall time to UTC in summer and winter", () => {
    expect(zonedToIso("2026-07-01", "19:30", "America/New_York")).toBe("2026-07-01T23:30:00.000Z");
    expect(zonedToIso("2026-12-01", "19:30", "America/New_York")).toBe("2026-12-02T00:30:00.000Z");
  });

  it("round-trips through the location's wall clock", () => {
    const iso = zonedToIso("2026-03-30", "01:15", "Europe/London");
    expect(isoToZoned(iso, "Europe/London")).toEqual({ date: "2026-03-30", time: "01:15" });
    expect(isoToZoned("2026-10-04T23:30:00Z", "Asia/Tokyo")).toEqual({ date: "2026-10-05", time: "08:30" });
  });

  it("knows today's date where the restaurant is", () => {
    const now = new Date("2026-10-05T02:00:00Z");
    expect(todayIn("America/Los_Angeles", now)).toBe("2026-10-04");
    expect(todayIn("UTC", now)).toBe("2026-10-05");
  });

  it("rounds up to the next quarter hour", () => {
    expect(nextQuarterHour("UTC", new Date("2026-10-04T18:01:00Z"))).toEqual({ date: "2026-10-04", time: "18:15" });
    expect(nextQuarterHour("UTC", new Date("2026-10-04T23:50:00Z"))).toEqual({ date: "2026-10-05", time: "00:00" });
  });

  it("counts whole minutes and never goes negative", () => {
    const now = new Date("2026-10-04T18:30:59Z");
    expect(minutesSince("2026-10-04T18:00:00Z", now)).toBe(30);
    expect(minutesSince("2026-10-04T19:00:00Z", now)).toBe(0);
  });
});
