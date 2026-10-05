import { describe, expect, it } from "vitest";

import {
  itemsSummary,
  newlyReady,
  pendingCollected,
  visibleOrders,
  waitingSeconds,
  type CounterOrder,
  type CounterOrders,
} from "./counter-orders";

const order = (n: number, extra: Partial<CounterOrder> = {}): CounterOrder => ({
  check_id: `check-${n}`,
  number: n,
  fired_at: "2026-10-05T12:00:00Z",
  ready_at: null,
  items: [{ name: "Fries", quantity: 1 }],
  ...extra,
});

const board = (preparing: CounterOrder[], ready: CounterOrder[]): CounterOrders => ({
  server_time: "2026-10-05T12:10:00Z",
  preparing,
  ready,
});

describe("counter orders (expo call the number)", () => {
  it("finds orders whose collected tap is still queued in the outbox", () => {
    const ids = pendingCollected([
      { url: "/api/v1/locations/loc/kitchen/counter-orders/check-4/collect" },
      { url: "/api/v1/locations/loc/kitchen/tickets/t1/bump" },
    ]);
    expect([...ids]).toEqual(["check-4"]);
  });

  it("hides a queued-collected order at once, from both lists", () => {
    const data = board([order(7)], [order(4), order(5)]);
    const shown = visibleOrders(data, new Set(["check-4"]));
    expect(shown.ready.map((o) => o.number)).toEqual([5]);
    expect(shown.preparing.map((o) => o.number)).toEqual([7]);
  });

  it("is empty before the first load", () => {
    expect(visibleOrders(undefined, new Set())).toEqual({ preparing: [], ready: [] });
  });

  it("announces only orders that turned ready after the first load", () => {
    expect(newlyReady(null, [order(4)])).toEqual([]);
    expect(newlyReady(new Set(["check-4"]), [order(4), order(5)]).map((o) => o.number)).toEqual([5]);
    expect(newlyReady(new Set(["check-4", "check-5"]), [order(4), order(5)])).toEqual([]);
  });

  it("summarises the bag with quantities only when more than one", () => {
    expect(
      itemsSummary({
        items: [
          { name: "Fries", quantity: 2 },
          { name: "Soda", quantity: 1 },
        ],
      }),
    ).toBe("2× Fries, Soda");
  });

  it("counts how long a ready order has waited by the server clock", () => {
    const ready = order(4, { ready_at: "2026-10-05T12:05:00Z" });
    const now = Date.parse("2026-10-05T12:06:00Z");
    expect(waitingSeconds(ready, now)).toBe(60);
    // The device clock runs 30 s behind the server: the wait is 30 s longer.
    expect(waitingSeconds(ready, now, 30_000)).toBe(90);
    expect(waitingSeconds(ready, Date.parse("2026-10-05T11:00:00Z"))).toBe(0);
  });
});
