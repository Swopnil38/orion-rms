import { describe, expect, it } from "vitest";

import {
  applyClean,
  applyClear,
  applyReservationStatus,
  applySeat,
  replaceSeatingId,
  applyWaitlistAction,
  applyWaitlistAdd,
  reservationActionStatus,
  tableStateKey,
  type Floor,
  type Reservation,
  type WaitlistEntry,
} from "./floor";

const NOW = "2026-10-04T18:00:00.000Z";

const floor: Floor = {
  plans: [],
  sections: [],
  tables: [
    {
      table: { id: "t1", floor_plan_id: "p", name: "1" },
      section_name: "",
      state: "available",
      seating: null,
      upcoming: null,
    },
    {
      table: { id: "t2", floor_plan_id: "p", name: "2" },
      section_name: "",
      state: "reserved",
      seating: null,
      upcoming: null,
    },
    {
      table: { id: "t3", floor_plan_id: "p", name: "3" },
      section_name: "",
      state: "needs_cleaning",
      seating: null,
      upcoming: null,
    },
  ],
};

describe("optimistic host updates (offline outbox)", () => {
  it("seats one party across combined tables at once", () => {
    const next = applySeat(floor, { tableIds: ["t1", "t2"], covers: 6, guestName: "Grace" }, "client-1", NOW);
    expect(next.tables.map((r) => r.state)).toEqual(["seated", "seated", "needs_cleaning"]);
    expect(next.tables[0]?.seating).toMatchObject({
      id: "client-1",
      covers: 6,
      table_ids: ["t1", "t2"],
      guest_name: "Grace",
    });
    expect(next.tables[1]?.seating?.id).toBe("client-1");
    expect(floor.tables[0]?.state).toBe("available");
  });

  it("clears a party's tables to needs cleaning, then clean restores them", () => {
    const seated = applySeat(floor, { tableIds: ["t1"], covers: 2 }, "s", NOW);
    const cleared = applyClear(seated, "s");
    expect(cleared.tables[0]).toMatchObject({ state: "needs_cleaning", seating: null });
    expect(applyClean(cleared, "t1").tables[0]?.state).toBe("available");
    expect(applyClean(floor, "t1").tables[0]?.state).toBe("available");
  });

  it("swaps the client seating id for the server id once synced", () => {
    const seated = applySeat(floor, { tableIds: ["t1", "t2"], covers: 4 }, "client-1", NOW);
    const synced = replaceSeatingId(seated, "client-1", "server-9");
    expect(synced.tables.slice(0, 2).map((r) => r.seating?.id)).toEqual(["server-9", "server-9"]);
    expect(synced.tables[2]?.seating).toBeNull();
  });

  it("moves a reservation through its statuses", () => {
    const rows = [{ id: "r1", status: "booked", arrived_at: null } as Reservation];
    expect(reservationActionStatus("arrive")).toBe("arrived");
    expect(reservationActionStatus("no_show")).toBe("no_show");
    expect(applyReservationStatus(rows, "r1", "arrived", NOW)[0]).toMatchObject({ status: "arrived", arrived_at: NOW });
    expect(applyReservationStatus(rows, "other", "canceled", NOW)[0]?.status).toBe("booked");
  });

  it("adds, notifies and removes waitlist parties", () => {
    const added = applyWaitlistAdd([], { name: "Linus", party_size: 2, quoted_minutes: 15 }, "local", NOW);
    expect(added[0]).toMatchObject({ id: "local", status: "waiting", phone: "", quoted_minutes: 15 });
    const notified = applyWaitlistAction(added as WaitlistEntry[], "local", "notify", NOW);
    expect(notified[0]).toMatchObject({ status: "notified", notified_at: NOW });
    expect(applyWaitlistAction(notified, "local", "cancel", NOW)).toEqual([]);
  });

  it("treats unknown table states as available", () => {
    expect(tableStateKey("mains_out")).toBe("mains_out");
    expect(tableStateKey("weird")).toBe("available");
  });
});
