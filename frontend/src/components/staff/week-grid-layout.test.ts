import { describe, expect, it } from "vitest";

import { buildWeekGrid, moveByDays, type GridShift } from "./week-grid-layout";

const NY = "America/New_York";
const WEEK = "2026-10-05";

function shift(id: string, userId: number | null, start: string, end: string, extra: Partial<GridShift> = {}) {
  return {
    id,
    user_id: userId,
    user_name: userId ? `User ${userId}` : "",
    role: "server",
    starts_at: start,
    ends_at: end,
    break_minutes: 0,
    status: "published",
    conflicts: [],
    ...extra,
  } satisfies GridShift;
}

const people = [
  { user_id: 2, name: "Zoe", roles: ["server"] },
  { user_id: 1, name: "Adam", roles: ["cook"] },
];

describe("buildWeekGrid (STF-03 week grid)", () => {
  it("puts open shifts first, then the team by name, each with seven day cells", () => {
    const grid = buildWeekGrid({ weekStart: WEEK, shifts: [], people, timeZone: NY });
    expect(grid.rows.map((r) => r.key)).toEqual(["open", "user-1", "user-2"]);
    for (const row of grid.rows) expect(row.cells).toHaveLength(7);
  });

  it("files a shift under the local day it starts, so an overnight close stays on its evening", () => {
    // Tuesday 20:00 to Wednesday 01:00 in New York (00:00–05:00 UTC Wednesday).
    const late = shift("a", 1, "2026-10-07T00:00:00Z", "2026-10-07T05:00:00Z");
    const grid = buildWeekGrid({ weekStart: WEEK, shifts: [late], people, timeZone: NY });
    const adam = grid.rows.find((r) => r.userId === 1)!;
    expect(adam.cells[1].map((s) => s.id)).toEqual(["a"]);
    expect(adam.cells[2]).toEqual([]);
  });

  it("sorts each cell by start and totals paid minutes per person and per day", () => {
    const evening = shift("b", 2, "2026-10-06T22:00:00Z", "2026-10-07T02:00:00Z", { break_minutes: 30 });
    const lunch = shift("c", 2, "2026-10-06T15:00:00Z", "2026-10-06T19:00:00Z");
    const open = shift("d", null, "2026-10-11T14:00:00Z", "2026-10-11T19:00:00Z", { status: "draft" });
    const grid = buildWeekGrid({ weekStart: WEEK, shifts: [evening, lunch, open], people, timeZone: NY });
    const zoe = grid.rows.find((r) => r.userId === 2)!;
    expect(zoe.cells[1].map((s) => s.id)).toEqual(["c", "b"]);
    expect(zoe.minutes).toBe(240 + 210);
    expect(grid.dayMinutes[1]).toBe(450);
    expect(grid.rows[0].cells[6].map((s) => s.id)).toEqual(["d"]);
    expect(grid.draftCount).toBe(1);
  });

  it("counts conflicts and keeps a row for someone no longer on the team", () => {
    const former = shift("e", 9, "2026-10-08T20:00:00Z", "2026-10-09T02:00:00Z", { conflicts: ["overtime", "rest"] });
    const grid = buildWeekGrid({ weekStart: WEEK, shifts: [former], people, timeZone: NY });
    const row = grid.rows.find((r) => r.userId === 9)!;
    expect(row.name).toBe("User 9");
    expect(row.conflictCount).toBe(1);
    expect(grid.conflictCount).toBe(1);
  });

  it("ignores shifts outside the week", () => {
    const next = shift("f", 1, "2026-10-13T20:00:00Z", "2026-10-14T02:00:00Z");
    const grid = buildWeekGrid({ weekStart: WEEK, shifts: [next], people, timeZone: NY });
    expect(grid.rows.flatMap((r) => r.cells.flat())).toEqual([]);
  });
});

describe("moveByDays", () => {
  it("keeps the wall-clock times when a drag crosses the DST change", () => {
    // Saturday 31 Oct 16:00–23:00 EDT moved to Monday 2 Nov (EST).
    const moved = moveByDays({ starts_at: "2026-10-31T20:00:00Z", ends_at: "2026-11-01T03:00:00Z" }, 2, NY);
    expect(moved).toEqual({ starts_at: "2026-11-02T21:00:00Z", ends_at: "2026-11-03T04:00:00Z" });
  });
});
