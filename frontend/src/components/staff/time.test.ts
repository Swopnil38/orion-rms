import { describe, expect, it } from "vitest";

import {
  addDays,
  businessDayIn,
  fromZoned,
  minutesBetween,
  minutesToClock,
  minutesToHours,
  mondayOf,
  paidMinutes,
  todayIn,
  toZoned,
  weekDays,
  weekdayOf,
} from "./time";

const NY = "America/New_York";

describe("calendar dates", () => {
  it("finds the Monday of a week and lists its seven days", () => {
    expect(weekdayOf("2026-10-05")).toBe(0); // Monday
    expect(weekdayOf("2026-10-04")).toBe(6); // Sunday
    expect(mondayOf("2026-10-04")).toBe("2026-09-28");
    expect(mondayOf("2026-10-05")).toBe("2026-10-05");
    expect(weekDays("2026-10-26")).toEqual([
      "2026-10-26",
      "2026-10-27",
      "2026-10-28",
      "2026-10-29",
      "2026-10-30",
      "2026-10-31",
      "2026-11-01",
    ]);
  });

  it("adds days across month, year and DST boundaries without drifting", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-11-01", 7)).toBe("2026-11-08");
    expect(addDays("2026-03-08", -7)).toBe("2026-03-01");
  });
});

describe("location time zone", () => {
  it("reads an instant as the location's wall clock, not the browser's", () => {
    expect(toZoned("2026-10-06T20:00:00Z", NY)).toEqual({ date: "2026-10-06", time: "16:00", minutes: 960 });
    // 02:30 UTC is still the previous evening in New York.
    expect(toZoned("2026-10-07T02:30:00Z", NY).date).toBe("2026-10-06");
  });

  it("turns a wall-clock time into the right instant on both sides of DST", () => {
    expect(fromZoned("2026-10-06", "16:00", NY)).toBe("2026-10-06T20:00:00Z"); // EDT, UTC-4
    expect(fromZoned("2026-12-01", "16:00", NY)).toBe("2026-12-01T21:00:00Z"); // EST, UTC-5
    expect(fromZoned("2026-11-01", "09:00", NY)).toBe("2026-11-01T14:00:00Z"); // day DST ends
    expect(fromZoned("2026-10-06", "16:00", "UTC")).toBe("2026-10-06T16:00:00Z");
  });

  it("round-trips any wall-clock time", () => {
    for (const time of ["00:00", "06:15", "12:00", "23:45"]) {
      const iso = fromZoned("2026-07-14", time, "Asia/Kolkata");
      expect(toZoned(iso, "Asia/Kolkata")).toMatchObject({ date: "2026-07-14", time });
    }
  });

  it("rolls the business day over at the location's cutoff, not at midnight", () => {
    // 02:30 local on Wednesday is still Tuesday's business day with a 04:00 cutoff.
    expect(businessDayIn(NY, "04:00:00", new Date("2026-10-07T06:30:00Z"))).toBe("2026-10-06");
    expect(businessDayIn(NY, "04:00:00", new Date("2026-10-07T08:30:00Z"))).toBe("2026-10-07");
    expect(businessDayIn(NY, "00:00:00", new Date("2026-10-07T06:30:00Z"))).toBe("2026-10-07");
  });

  it("knows today's date in the location", () => {
    const now = new Date("2026-10-07T02:30:00Z");
    expect(todayIn(NY, now)).toBe("2026-10-06");
    expect(todayIn("UTC", now)).toBe("2026-10-07");
  });
});

describe("durations", () => {
  it("shows minutes as two-decimal hours with integer maths", () => {
    expect(minutesToHours(0)).toBe("0.00");
    expect(minutesToHours(450)).toBe("7.50");
    expect(minutesToHours(20)).toBe("0.33");
    expect(minutesToHours(40)).toBe("0.67");
    expect(minutesToHours(1)).toBe("0.02"); // 0.0166… rounds half up
    expect(minutesToHours(2400)).toBe("40.00");
    expect(minutesToHours(-90)).toBe("-1.50");
  });

  it("shows minutes as h:mm", () => {
    expect(minutesToClock(0)).toBe("0:00");
    expect(minutesToClock(65)).toBe("1:05");
    expect(minutesToClock(600)).toBe("10:00");
  });

  it("counts paid shift minutes net of the break", () => {
    expect(minutesBetween("2026-10-06T20:00:00Z", "2026-10-07T03:00:00Z")).toBe(420);
    expect(paidMinutes({ starts_at: "2026-10-06T20:00:00Z", ends_at: "2026-10-07T03:00:00Z", break_minutes: 30 })).toBe(
      390,
    );
    expect(paidMinutes({ starts_at: "2026-10-06T20:00:00Z", ends_at: "2026-10-06T20:10:00Z", break_minutes: 30 })).toBe(
      0,
    );
  });
});
