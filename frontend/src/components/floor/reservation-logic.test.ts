import { describe, expect, it } from "vitest";

import type { Reservation, WaitlistEntry } from "@/lib/api/floor";

import { canNoShow, durationFor, finished, isRunningLate, upcoming, waitProgress } from "./reservation-logic";

function booking(over: Partial<Reservation>): Reservation {
  return {
    id: "r1",
    guest_id: "g1",
    guest_name: "Grace Hopper",
    guest_phone: "",
    guest_notes: "",
    guest_allergies: [],
    guest_visit_count: 0,
    guest_no_show_count: 0,
    party_size: 4,
    starts_at: "2026-10-04T19:00:00Z",
    duration_minutes: 105,
    status: "booked",
    notes: "",
    occasion: "",
    tags: [],
    source: "phone",
    is_late: false,
    arrived_at: null,
    table_ids: [],
    ...over,
  };
}

describe("durationFor (FOH-03 default duration by party size)", () => {
  const settings = { durations: { "2": 90, "4": 105, "6": 120 }, default_duration_minutes: 150 };
  it("uses the smallest bracket that fits the party", () => {
    expect(durationFor(settings, 1)).toBe(90);
    expect(durationFor(settings, 2)).toBe(90);
    expect(durationFor(settings, 3)).toBe(105);
    expect(durationFor(settings, 6)).toBe(120);
  });
  it("falls back to the default for larger parties or no brackets", () => {
    expect(durationFor(settings, 7)).toBe(150);
    expect(durationFor({ durations: {}, default_duration_minutes: 120 }, 2)).toBe(120);
  });
});

describe("reservation lists", () => {
  it("keeps only parties still to seat, earliest first", () => {
    const rows = [
      booking({ id: "late", starts_at: "2026-10-04T20:00:00Z" }),
      booking({ id: "gone", status: "canceled" }),
      booking({ id: "early", starts_at: "2026-10-04T18:00:00Z", status: "arrived" }),
      booking({ id: "seated", status: "seated" }),
    ];
    expect(upcoming(rows).map((r) => r.id)).toEqual(["early", "late"]);
    expect(finished(rows).map((r) => r.id)).toEqual(["gone", "seated"]);
  });

  it("allows a no-show only after the booking time (J-05)", () => {
    const r = booking({});
    expect(canNoShow(r, new Date("2026-10-04T18:59:00Z"))).toBe(false);
    expect(canNoShow(r, new Date("2026-10-04T19:00:00Z"))).toBe(true);
    expect(canNoShow(booking({ status: "arrived" }), new Date("2026-10-04T20:00:00Z"))).toBe(false);
  });

  it("flags bookings past the grace period that have not arrived", () => {
    const r = booking({});
    expect(isRunningLate(r, new Date("2026-10-04T19:15:00Z"), 15)).toBe(false);
    expect(isRunningLate(r, new Date("2026-10-04T19:16:00Z"), 15)).toBe(true);
    expect(isRunningLate(booking({ status: "arrived" }), new Date("2026-10-04T21:00:00Z"), 15)).toBe(false);
  });
});

describe("waitProgress (FOH-04 quoted vs actual)", () => {
  const entry = { created_at: "2026-10-04T18:00:00Z", quoted_minutes: 20 } as WaitlistEntry;
  it("counts minutes waited and passes the quote after it", () => {
    expect(waitProgress(entry, new Date("2026-10-04T18:20:30Z"))).toEqual({ waited: 20, overQuote: false });
    expect(waitProgress(entry, new Date("2026-10-04T18:21:00Z"))).toEqual({ waited: 21, overQuote: true });
  });
});
