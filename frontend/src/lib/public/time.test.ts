import { describe, expect, it } from "vitest";

import { addDays, bookingWindow, isoToLocal, todayIn, zonedToIso } from "./time";

describe("todayIn", () => {
  it("reads the date in the restaurant's zone, not UTC", () => {
    const now = new Date("2026-03-01T02:30:00Z");
    expect(todayIn("UTC", now)).toBe("2026-03-01");
    expect(todayIn("America/New_York", now)).toBe("2026-02-28");
    expect(todayIn("Asia/Tokyo", now)).toBe("2026-03-01");
  });
});

describe("addDays", () => {
  it("rolls over months and years", () => {
    expect(addDays("2026-02-27", 2)).toBe("2026-03-01");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
  });
});

describe("bookingWindow", () => {
  it("allows today through the advance window", () => {
    expect(bookingWindow("UTC", 60, new Date("2026-10-05T12:00:00Z"))).toEqual({
      min: "2026-10-05",
      max: "2026-12-04",
    });
  });
});

describe("zonedToIso", () => {
  it("converts a wall-clock time in the zone to a UTC instant", () => {
    expect(zonedToIso("2026-10-05", "19:00", "UTC")).toBe("2026-10-05T19:00:00.000Z");
    expect(zonedToIso("2026-07-01", "19:00", "America/New_York")).toBe("2026-07-01T23:00:00.000Z");
    expect(zonedToIso("2026-01-15", "19:00", "America/New_York")).toBe("2026-01-16T00:00:00.000Z");
  });

  it("handles the day daylight saving starts", () => {
    // US clocks spring forward on 8 March 2026: 20:00 local is already EDT (UTC-4).
    expect(zonedToIso("2026-03-08", "20:00", "America/New_York")).toBe("2026-03-09T00:00:00.000Z");
  });

  it("round-trips with isoToLocal", () => {
    const iso = zonedToIso("2026-11-01", "18:30", "Europe/London");
    expect(isoToLocal(iso, "Europe/London")).toEqual({ date: "2026-11-01", time: "18:30" });
  });
});
