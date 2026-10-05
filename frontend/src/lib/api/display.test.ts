import { describe, expect, it } from "vitest";

import { thanksRemainingMs, type CustomerDisplayState } from "./display";

const money = (amount: number) => ({ amount, currency: "USD" });

const display = (extra: Partial<CustomerDisplayState> = {}): CustomerDisplayState => ({
  state: "thanks",
  server_time: "2026-10-05T12:00:00Z",
  check_id: "c1",
  number: 4,
  mode: "counter",
  version: 3,
  lines: [],
  subtotal: money(0),
  discount_total: money(0),
  service_charge_total: money(0),
  tax_total: money(0),
  total: money(0),
  paid_total: money(0),
  balance_due: money(0),
  thanks_until: "2026-10-05T12:00:20Z",
  loyalty: null,
  loyalty_invite: true,
  ...extra,
});

describe("thanksRemainingMs", () => {
  it("is null unless the thank-you is showing", () => {
    expect(thanksRemainingMs(display({ state: "order" }), 0, 0)).toBeNull();
    expect(thanksRemainingMs(display({ thanks_until: null }), 0, 0)).toBeNull();
  });

  it("counts down on the server clock even when the device clock is off", () => {
    // Fetched when the device thought it was 11:59:00 (a minute behind the server).
    const fetchedAt = Date.parse("2026-10-05T11:59:00Z");
    expect(thanksRemainingMs(display(), fetchedAt, fetchedAt)).toBe(20_000);
    expect(thanksRemainingMs(display(), fetchedAt + 5_000, fetchedAt)).toBe(15_000);
  });

  it("never goes negative", () => {
    const fetchedAt = Date.parse("2026-10-05T12:00:00Z");
    expect(thanksRemainingMs(display(), fetchedAt + 60_000, fetchedAt)).toBe(0);
  });
});
