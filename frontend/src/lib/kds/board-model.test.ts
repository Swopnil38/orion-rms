import { describe, expect, it } from "vitest";

import {
  agingLevel,
  allDayCounts,
  applyKitchenOps,
  changesDish,
  formatElapsed,
  groupByCourse,
  mergeTicket,
  parseKitchenOp,
  ticketAgeSeconds,
  unacknowledgedAllergies,
} from "./board-model";
import { makeItem, makeTicket } from "./test-fixtures";

const station = { amber_after: 300, orange_after: 600, red_after: 900 };

describe("KDS-03 ticket aging", () => {
  it("colours by the station thresholds, boundaries inclusive", () => {
    expect(agingLevel(0, station)).toBe("fresh");
    expect(agingLevel(299, station)).toBe("fresh");
    expect(agingLevel(300, station)).toBe("aging");
    expect(agingLevel(599, station)).toBe("aging");
    expect(agingLevel(600, station)).toBe("late");
    expect(agingLevel(900, station)).toBe("overdue");
    expect(agingLevel(5000, station)).toBe("overdue");
  });

  it("uses per-station thresholds", () => {
    const fast = { amber_after: 60, orange_after: 120, red_after: 180 };
    expect(agingLevel(130, fast)).toBe("late");
    expect(agingLevel(130, station)).toBe("fresh");
  });

  it("computes age on the server clock and never goes negative", () => {
    const ticket = { fired_at: "2026-10-04T18:00:00Z", done_at: null };
    const fired = Date.parse(ticket.fired_at);
    expect(ticketAgeSeconds(ticket, fired + 65_000)).toBe(65);
    // Device clock is 30 s behind the server: the server-side age is 30 s more.
    expect(ticketAgeSeconds(ticket, fired + 65_000, 30_000)).toBe(95);
    expect(ticketAgeSeconds(ticket, fired - 10_000)).toBe(0);
    expect(ticketAgeSeconds({ ...ticket, done_at: "2026-10-04T18:02:00Z" }, fired + 999_000)).toBe(120);
  });

  it("formats elapsed time", () => {
    expect(formatElapsed(0)).toBe("0:00");
    expect(formatElapsed(65)).toBe("1:05");
    expect(formatElapsed(3725)).toBe("1:02:05");
  });
});

describe("queued kitchen writes", () => {
  it("parses outbox URLs back into operations", () => {
    const base = "/api/v1/locations/loc/kitchen";
    expect(parseKitchenOp(`${base}/tickets/t1/bump`)).toEqual({ kind: "bumpTicket", ticketId: "t1" });
    expect(parseKitchenOp(`${base}/tickets/t1/start`)).toEqual({ kind: "start", ticketId: "t1" });
    expect(parseKitchenOp(`${base}/ticket-items/i1/bump`)).toEqual({ kind: "bumpItem", itemId: "i1" });
    expect(parseKitchenOp(`${base}/ticket-items/i1/acknowledge-allergy`)).toEqual({ kind: "ackAllergy", itemId: "i1" });
    expect(parseKitchenOp(`${base}/stations/s1/recall`)).toEqual({ kind: "recall", stationId: "s1" });
    expect(parseKitchenOp("/api/v1/locations/loc/checks/c1/send")).toBeNull();
  });

  it("KDS-05: bumping a ticket removes it at once", () => {
    const a = makeTicket();
    const b = makeTicket();
    expect(applyKitchenOps([a, b], [{ kind: "bumpTicket", ticketId: a.id }]).map((t) => t.id)).toEqual([b.id]);
  });

  it("KDS-05: bumping items marks them done and the last one finishes the ticket", () => {
    const first = makeItem();
    const second = makeItem();
    const voided = makeItem({ status: "voided" });
    const ticket = makeTicket({ items: [first, second, voided] });
    const one = applyKitchenOps([ticket], [{ kind: "bumpItem", itemId: first.id }]);
    expect(one).toHaveLength(1);
    expect(one[0]!.status).toBe("in_progress");
    expect(one[0]!.items[0]!.status).toBe("done");
    const both = applyKitchenOps(
      [ticket],
      [
        { kind: "bumpItem", itemId: first.id },
        { kind: "bumpItem", itemId: second.id },
      ],
    );
    expect(both).toEqual([]);
  });

  it("KDS-04: an unacknowledged allergy blocks the bump until the acknowledgement is queued first", () => {
    const allergic = makeItem({ allergy: "peanuts" });
    const ticket = makeTicket({ items: [allergic] });
    expect(unacknowledgedAllergies(ticket)).toEqual([allergic]);
    expect(applyKitchenOps([ticket], [{ kind: "bumpTicket", ticketId: ticket.id }])).toHaveLength(1);
    expect(applyKitchenOps([ticket], [{ kind: "bumpItem", itemId: allergic.id }])[0]!.items[0]!.status).toBe("pending");
    const acked = applyKitchenOps(
      [ticket],
      [
        { kind: "ackAllergy", itemId: allergic.id },
        { kind: "bumpTicket", ticketId: ticket.id },
      ],
    );
    expect(acked).toEqual([]);
  });

  it("starting marks a new ticket in progress; recall waits for the server", () => {
    const ticket = makeTicket();
    expect(applyKitchenOps([ticket], [{ kind: "start", ticketId: ticket.id }])[0]!.status).toBe("in_progress");
    expect(applyKitchenOps([ticket], [{ kind: "recall", stationId: "grill" }])).toEqual([ticket]);
  });

  it("replaying the same bump twice is harmless", () => {
    const ticket = makeTicket({ items: [makeItem(), makeItem()] });
    const op = { kind: "bumpItem" as const, itemId: ticket.items[0]!.id };
    const once = applyKitchenOps([ticket], [op]);
    expect(applyKitchenOps([ticket], [op, op])).toEqual(once);
  });
});

describe("merging server ticket bodies", () => {
  it("inserts by fire time, replaces, and drops done tickets", () => {
    const early = makeTicket({ fired_at: "2026-10-04T18:00:00Z" });
    const late = makeTicket({ fired_at: "2026-10-04T18:10:00Z" });
    const middle = makeTicket({ fired_at: "2026-10-04T18:05:00Z" });
    const merged = mergeTicket([early, late], middle);
    expect(merged.map((t) => t.id)).toEqual([early.id, middle.id, late.id]);
    expect(mergeTicket(merged, { ...middle, status: "done", version: 2 }).map((t) => t.id)).toEqual([
      early.id,
      late.id,
    ]);
  });

  it("ignores a body older than what is shown", () => {
    const ticket = makeTicket({ version: 5, status: "in_progress" });
    expect(mergeTicket([ticket], { ...ticket, version: 4, status: "done" })).toEqual([ticket]);
  });
});

describe("KDS-05 all day", () => {
  it("sums pending quantities by item across tickets, most first", () => {
    const tickets = [
      makeTicket({
        items: [
          makeItem({ name: "Fries", quantity: 2 }),
          makeItem({ name: "Burger" }),
          makeItem({ name: "Fries", status: "done" }),
        ],
      }),
      makeTicket({ items: [makeItem({ name: "Fries", quantity: 1 }), makeItem({ name: "Burger", status: "voided" })] }),
    ];
    expect(allDayCounts(tickets)).toEqual([
      { name: "Fries", quantity: 3 },
      { name: "Burger", quantity: 1 },
    ]);
    expect(allDayCounts([])).toEqual([]);
  });
});

describe("ticket layout helpers", () => {
  it("groups consecutive items by course", () => {
    const items = [makeItem({ course: "starter" }), makeItem({ course: "starter" }), makeItem({ course: "main" })];
    expect(groupByCourse(items).map((g) => [g.course, g.items.length])).toEqual([
      ["starter", 2],
      ["main", 1],
    ]);
  });

  it("flags modifiers that change the dish", () => {
    expect(changesDish("No onions")).toBe(true);
    expect(changesDish("  without cheese")).toBe(true);
    expect(changesDish("Medium rare")).toBe(false);
    expect(changesDish("Nori")).toBe(false);
  });
});
