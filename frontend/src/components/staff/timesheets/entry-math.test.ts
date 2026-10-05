import { describe, expect, it } from "vitest";

import { breakMinutes, sumBy, workedMinutes } from "./entry-math";

const entry = {
  clock_in: "2026-10-06T20:00:00Z",
  clock_out: "2026-10-07T04:00:00Z",
  breaks: [
    { started_at: "2026-10-06T23:00:00Z", ended_at: "2026-10-06T23:30:00Z", paid: false },
    { started_at: "2026-10-07T01:00:00Z", ended_at: "2026-10-07T01:10:00Z", paid: true },
  ],
};

describe("workedMinutes (STF-05/06)", () => {
  it("subtracts unpaid breaks only", () => {
    expect(workedMinutes(entry, "2026-10-07T05:00:00Z")).toBe(480 - 30);
    expect(breakMinutes(entry, "2026-10-07T05:00:00Z")).toEqual({ paid: 10, unpaid: 30 });
  });

  it("counts an open entry and an open break up to now", () => {
    const open = {
      clock_in: "2026-10-06T20:00:00Z",
      clock_out: null,
      breaks: [{ started_at: "2026-10-06T22:00:00Z", ended_at: null, paid: false }],
    };
    expect(workedMinutes(open, "2026-10-06T22:20:00Z")).toBe(120);
  });

  it("never goes negative", () => {
    const odd = {
      clock_in: "2026-10-06T20:00:00Z",
      clock_out: "2026-10-06T20:10:00Z",
      breaks: [{ started_at: "2026-10-06T19:00:00Z", ended_at: "2026-10-06T20:10:00Z", paid: false }],
    };
    expect(workedMinutes(odd, "2026-10-06T21:00:00Z")).toBe(0);
  });

  it("sums a column", () => {
    expect(sumBy([{ m: 30 }, { m: 45 }], (r) => r.m)).toBe(75);
  });
});
