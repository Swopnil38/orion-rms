import { describe, expect, it } from "vitest";

import type { StaffGuestOrder } from "@/lib/api/public";

import { newOrderIds, waitingMinutes } from "./guest-orders";

const order = (id: string): StaffGuestOrder => ({
  id,
  status: "pending",
  table_id: "t1",
  table_name: "12",
  check_id: "c1",
  note: "",
  created_at: "2026-10-05T18:00:00Z",
  decided_at: null,
  items: [],
});

describe("guest order alerts (FOH-06)", () => {
  it("announces nothing on the first look, then only orders not seen before", () => {
    expect(newOrderIds(null, [order("a"), order("b")])).toEqual([]);
    expect(newOrderIds(new Set(["a"]), [order("a"), order("b")])).toEqual(["b"]);
    expect(newOrderIds(new Set(["a", "b"]), [order("a")])).toEqual([]);
  });

  it("counts waiting minutes without going negative", () => {
    const created = "2026-10-05T18:00:00Z";
    expect(waitingMinutes(created, new Date("2026-10-05T18:07:30Z"))).toBe(7);
    expect(waitingMinutes(created, new Date("2026-10-05T17:59:00Z"))).toBe(0);
  });
});
