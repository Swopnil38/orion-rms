import { describe, expect, it } from "vitest";

import { fromRows, toRows, validateWeek } from "./availability-model";

describe("availability editor model (STF-02)", () => {
  it("groups API rows by weekday and round-trips them", () => {
    const rows = [
      { weekday: 1, start_time: "17:00:00", end_time: "23:00:00" },
      { weekday: 1, start_time: "09:00:00", end_time: "13:00:00" },
      { weekday: 5, start_time: "10:00:00", end_time: "22:00:00" },
    ];
    const week = fromRows(rows);
    expect(week).toHaveLength(7);
    expect(week[1]).toEqual([
      { start: "09:00", end: "13:00" },
      { start: "17:00", end: "23:00" },
    ]);
    expect(toRows(week)).toEqual([
      { weekday: 1, start_time: "09:00", end_time: "13:00" },
      { weekday: 1, start_time: "17:00", end_time: "23:00" },
      { weekday: 5, start_time: "10:00", end_time: "22:00" },
    ]);
  });

  it("flags windows that end before they start, overlap, or are blank", () => {
    const week = fromRows([]);
    week[0] = [
      { start: "09:00", end: "13:00" },
      { start: "12:00", end: "15:00" },
    ];
    week[2] = [{ start: "18:00", end: "17:00" }];
    week[3] = [{ start: "", end: "17:00" }];
    const problems = validateWeek(week);
    expect(problems.get("0-1")).toBe("overlap");
    expect(problems.get("0-0")).toBeUndefined();
    expect(problems.get("2-0")).toBe("order");
    expect(problems.get("3-0")).toBe("empty");
  });

  it("accepts back-to-back windows", () => {
    const week = fromRows([]);
    week[4] = [
      { start: "09:00", end: "13:00" },
      { start: "13:00", end: "17:00" },
    ];
    expect(validateWeek(week).size).toBe(0);
  });
});
