import { describe, expect, it } from "vitest";

import type { TableState } from "@/lib/api/floor";

import { canSeatAt, draftCovers, draftTableIds, seatFit, toggleTable } from "./seat-draft";

function row(id: string, state: string, seats = 4, combinable = true): TableState {
  return {
    table: { id, floor_plan_id: "p", name: id.toUpperCase(), seats_max: seats, combinable },
    section_name: "",
    state,
    seating: null,
    upcoming: null,
  };
}

describe("seating a party (FOH-02, J-05, J-06)", () => {
  const rows = [
    row("t1", "available", 2),
    row("t2", "reserved", 4),
    row("t3", "seated"),
    row("t4", "available", 2, false),
  ];

  it("only offers tables nobody is sitting at", () => {
    expect(rows.map(canSeatAt)).toEqual([true, true, false, true]);
    expect(canSeatAt(row("t5", "needs_cleaning"))).toBe(true);
    expect(canSeatAt(row("t6", "check_dropped"))).toBe(false);
  });

  it("combines tables and checks the party fits", () => {
    const ids = toggleTable(toggleTable([], "t1"), "t2");
    expect(ids).toEqual(["t1", "t2"]);
    expect(seatFit(rows, ids, 6)).toMatchObject({ capacity: 6, tooSmall: false, combinable: true, names: "T1 + T2" });
    expect(seatFit(rows, ids, 7).tooSmall).toBe(true);
    expect(seatFit(rows, ids, 2).reservedForOthers).toBe(true);
    expect(toggleTable(ids, "t1")).toEqual(["t2"]);
  });

  it("flags tables that cannot be combined", () => {
    expect(seatFit(rows, ["t1", "t4"], 2).combinable).toBe(false);
    expect(seatFit(rows, ["t4"], 2).combinable).toBe(true);
  });

  it("preselects the booking's free held tables and uses its party size", () => {
    const reservation = { party_size: 4, table_ids: ["t2", "t3"], guest_id: "g" } as never;
    const draft = { kind: "reservation", reservation } as const;
    expect(draftTableIds(draft, rows)).toEqual(["t2"]);
    expect(draftCovers(draft)).toBe(4);
    expect(draftCovers({ kind: "walkin", guest: null })).toBe(2);
  });
});
