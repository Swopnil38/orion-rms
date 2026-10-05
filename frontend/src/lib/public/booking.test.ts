import { describe, expect, it } from "vitest";

import type { PublicAvailability } from "@/lib/api/public";

import { bookingProblems, hasAnySlot, slotStillOffered, toBookRequest, type BookingDraft } from "./booking";

const draft = (over: Partial<BookingDraft> = {}): BookingDraft => ({
  name: "Ada Lovelace",
  phone: "",
  email: "ada@example.com",
  notes: "",
  occasion: "",
  slot: "2026-10-10T18:00:00Z",
  partySize: 2,
  captchaToken: "",
  ...over,
});

const availability: PublicAvailability = {
  date: "2026-10-10",
  party_size: 2,
  deposit: { amount: 0, currency: "USD" },
  slots: [
    { starts_at: "2026-10-10T18:00:00Z", available: true },
    { starts_at: "2026-10-10T18:30:00Z", available: false },
  ],
};

describe("bookingProblems (FOH-05)", () => {
  it("accepts a name with an email or a phone", () => {
    expect(bookingProblems(draft())).toEqual({});
    expect(bookingProblems(draft({ email: "", phone: "+15550100" }))).toEqual({});
  });

  it("needs a slot, a name and some way to reach the guest", () => {
    expect(bookingProblems(draft({ slot: null, name: "  ", email: "" }))).toEqual({
      slot: true,
      name: true,
      contact: true,
    });
  });

  it("flags a malformed email", () => {
    expect(bookingProblems(draft({ email: "ada@" }))).toEqual({ email: true });
  });
});

describe("toBookRequest", () => {
  it("trims text and carries the chosen slot and party size", () => {
    const body = toBookRequest(draft({ name: "  Ada ", notes: " window " }));
    expect(body).toMatchObject({ starts_at: "2026-10-10T18:00:00Z", party_size: 2, name: "Ada", notes: "window" });
  });
});

describe("availability helpers", () => {
  it("knows whether a picked slot is still offered", () => {
    expect(slotStillOffered(availability, "2026-10-10T18:00:00Z")).toBe(true);
    expect(slotStillOffered(availability, "2026-10-10T18:30:00Z")).toBe(false);
    expect(slotStillOffered(undefined, "2026-10-10T18:00:00Z")).toBe(false);
    expect(slotStillOffered(availability, null)).toBe(false);
  });

  it("detects a fully booked day", () => {
    expect(hasAnySlot(availability)).toBe(true);
    expect(hasAnySlot({ ...availability, slots: [{ starts_at: "x", available: false }] })).toBe(false);
    expect(hasAnySlot({ ...availability, slots: [] })).toBe(false);
  });
});
