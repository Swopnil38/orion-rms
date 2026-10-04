import { describe, expect, it } from "vitest";

import type { TableRow } from "@/lib/api/floor";

import {
  freeSpot,
  keyDelta,
  layoutProblems,
  moveBy,
  nextTableName,
  percentBox,
  planBounds,
  toLayoutWrite,
} from "./layout";

const table = (over: Partial<TableRow>): TableRow => ({
  id: "t1",
  floor_plan_id: "p1",
  name: "1",
  x: 60,
  y: 60,
  width: 80,
  height: 80,
  seats_min: 1,
  seats_max: 4,
  ...over,
});

describe("floor plan geometry (FOH-01)", () => {
  it("sizes the plan to fit every table with a margin", () => {
    expect(planBounds([])).toEqual({ width: 800, height: 480 });
    expect(planBounds([table({ x: 1000, y: 600, width: 120 })])).toEqual({ width: 1160, height: 720 });
  });

  it("positions tables in percentages of the plan", () => {
    expect(percentBox({ x: 100, y: 50, width: 80, height: 40 }, { width: 800, height: 400 })).toEqual({
      left: "12.5%",
      top: "12.5%",
      width: "10%",
      height: "10%",
    });
  });

  it("moves on the grid and stays on the plan", () => {
    expect(moveBy(table({}), 13, -4)).toMatchObject({ x: 70, y: 60 });
    expect(moveBy(table({ x: 0, y: 0 }), -50, -50)).toMatchObject({ x: 0, y: 0 });
    expect(moveBy(table({ x: 3990 }), 100, 0)).toMatchObject({ x: 4000 });
  });

  it("maps arrow keys to grid steps, Shift for bigger steps", () => {
    expect(keyDelta("ArrowRight", false)).toEqual([10, 0]);
    expect(keyDelta("ArrowUp", true)).toEqual([0, -50]);
    expect(keyDelta("Enter", false)).toBeNull();
  });

  it("names and places new tables", () => {
    expect(nextTableName([table({ name: "12" }), table({ name: "P1" })])).toBe("13");
    expect(nextTableName([])).toBe("1");
    expect(freeSpot([table({ x: 40, y: 40 })])).toEqual({ x: 160, y: 40 });
  });

  it("finds problems the server would reject", () => {
    const rows = [
      table({ id: "a", name: "5" }),
      table({ id: "b", name: " 5 " }),
      table({ id: "c", name: "", seats_min: 6, seats_max: 4 }),
    ];
    expect(layoutProblems(rows)).toEqual([
      { tableKey: "a", problem: "duplicate" },
      { tableKey: "b", problem: "duplicate" },
      { tableKey: "c", problem: "name" },
      { tableKey: "c", problem: "seats" },
    ]);
  });

  it("writes only real ids and drops archived sections", () => {
    const body = toLayoutWrite(
      [table({ id: "new-1", section_id: "gone" }), table({ id: "t9", section_id: "s1" })],
      new Set(["s1"]),
    );
    expect(body[0]).not.toHaveProperty("id");
    expect(body[0]?.section_id).toBeNull();
    expect(body[1]).toMatchObject({ id: "t9", section_id: "s1", name: "1" });
  });
});
