import { describe, expect, it } from "vitest";

import {
  bandLayout,
  cardActions,
  factorText,
  parseDrivers,
  flattenEvidence,
  parseDraftSchedule,
  parsePoPayload,
  parseQuantity,
  poTotal,
  riskTone,
  severityTone,
  snoozeUntil,
} from "./logic";

describe("flattenEvidence (PLT-07: every alert shows its evidence)", () => {
  it("flattens nested objects, formats basis points and joins scalar lists", () => {
    const rows = flattenEvidence({
      server_rate_bp: 1250,
      events: 7,
      period: ["2026-09-01", "2026-09-28"],
      detail: { rule: ">= 2x", on: true },
      empty: [],
      nothing: null,
    });
    expect(rows).toEqual([
      { path: "server_rate_bp", label: "Server rate", value: "12.5%" },
      { path: "events", label: "Events", value: "7" },
      { path: "period", label: "Period", value: "2026-09-01, 2026-09-28" },
      { path: "detail.rule", label: "Rule", value: ">= 2x" },
      { path: "detail.on", label: "On", value: "yes" },
    ]);
  });

  it("walks lists of objects and returns nothing for non-objects", () => {
    expect(flattenEvidence([{ a: 1 }])).toEqual([]);
    expect(flattenEvidence({ needs: [{ day: "2026-10-05", headcount: 2 }] }).map((r) => r.path)).toEqual([
      "needs.0.day",
      "needs.0.headcount",
    ]);
  });
});

describe("card actions and tones", () => {
  it("only open actionable cards can be approved; snoozed ones can still be dismissed", () => {
    expect(cardActions({ status: "open", actionable: true })).toEqual({ approve: true, snooze: true, dismiss: true });
    expect(cardActions({ status: "open", actionable: false }).approve).toBe(false);
    expect(cardActions({ status: "snoozed", actionable: true })).toEqual({
      approve: true,
      snooze: false,
      dismiss: true,
    });
    expect(cardActions({ status: "approved", actionable: true })).toEqual({
      approve: false,
      snooze: false,
      dismiss: false,
    });
  });

  it("maps severity and no-show level to tones", () => {
    expect(severityTone("critical")).toBe("danger");
    expect(severityTone("warning")).toBe("warning");
    expect(severityTone("info")).toBe("info");
    expect(riskTone("high")).toBe("danger");
    expect(riskTone("medium")).toBe("warning");
    expect(riskTone("low")).toBe("neutral");
  });

  it("snoozes to a future timestamp", () => {
    expect(snoozeUntil(new Date("2026-10-05T10:00:00Z"), 4)).toBe("2026-10-05T14:00:00.000Z");
  });
});

describe("suggested purchase order (AI-ATLAS)", () => {
  const payload = {
    supplier_id: "s1",
    lines: [
      {
        ingredient_id: "i1",
        ingredient_name: "Flour",
        unit_name: "25 kg sack",
        quantity: "3",
        unit_price: 1850,
        why: "w",
      },
      { ingredient_id: "i2", ingredient_name: "Eggs", purchase_unit_id: "u2", quantity: "2.5", unit_price: 1000 },
    ],
  };

  it("parses the payload and totals the lines in cents, rounding half up", () => {
    const parsed = parsePoPayload(payload);
    expect(parsed?.lines).toHaveLength(2);
    expect(parsed?.lines[1].purchase_unit_id).toBe("u2");
    expect(poTotal(parsed!.lines)).toBe(3 * 1850 + 2500);
    expect(poTotal([{ quantity: "0.5", unit_price: 5 }])).toBe(3);
  });

  it("rejects malformed payloads and quantities", () => {
    expect(parsePoPayload({ supplier_id: "s", lines: [{}] })).toBeNull();
    expect(parsePoPayload(null)).toBeNull();
    expect(parseQuantity("3")).toBe(3);
    expect(parseQuantity("2.5")).toBe(2.5);
    expect(parseQuantity("-1")).toBeNull();
    expect(parseQuantity("abc")).toBeNull();
    expect(parseQuantity("")).toBeNull();
  });
});

describe("forecast drivers and band layout (AI-ATLAS)", () => {
  it("parses holiday, weather and weekday basis from the stored inputs", () => {
    const drivers = parseDrivers({
      method: "weighted same-weekday mean",
      days: ["2026-09-28", "2026-09-21"],
      holiday: "Columbus Day",
      holiday_factor: "1.1",
      weather: { temp_max_c: "31", precipitation_probability: 70 },
      weather_factor: "0.9",
      weather_reasons: ["rain likely"],
      factor: "0.99",
    });
    expect(drivers?.days).toHaveLength(2);
    expect(drivers?.holiday).toBe("Columbus Day");
    expect(drivers?.weather).toEqual({ tempMaxC: "31", rainPercent: 70 });
    expect(factorText(drivers!.holidayFactor)).toBe("+10%");
    expect(factorText(drivers!.weatherFactor)).toBe("-10%");
    expect(factorText(1)).toBeNull();
    expect(parseDrivers({})).toBeNull();
    expect(parseDrivers({ days: [], holiday: null, weather: null })?.weather).toBeNull();
  });

  it("lays the band out on the track and clamps it", () => {
    expect(bandLayout(50, 40, 60, 100)).toEqual({ bandLeft: 40, bandWidth: 20, marker: 50 });
    expect(bandLayout(5, 0, 500, 100).bandWidth).toBe(100);
    expect(bandLayout(1, 0, 1, 0)).toEqual({ bandLeft: 0, bandWidth: 0, marker: 0 });
  });
});

describe("draft schedule (AI-VANGUARD)", () => {
  it("parses assigned and open shifts", () => {
    const parsed = parseDraftSchedule({
      week_start: "2026-10-12",
      shifts: [
        {
          user_id: 4,
          user_name: "Sofia",
          role: "server",
          starts_at: "2026-10-12T20:00:00Z",
          ends_at: "2026-10-13T02:00:00Z",
          daypart: "Dinner",
        },
        {
          user_id: null,
          role: "cook",
          starts_at: "2026-10-13T20:00:00Z",
          ends_at: "2026-10-14T02:00:00Z",
          why_open: "nobody free",
        },
      ],
    });
    expect(parsed?.shifts.map((s) => s.user_id)).toEqual([4, null]);
    expect(parsed?.shifts[1].why_open).toBe("nobody free");
    expect(parseDraftSchedule({ week_start: "x", shifts: [{ role: "a" }] })).toBeNull();
  });
});
