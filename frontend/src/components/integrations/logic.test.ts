import { describe, expect, it } from "vitest";

import {
  addDays,
  apiKeyState,
  changedMapping,
  firstOfMonth,
  mappingProgress,
  maskedKey,
  msgKey,
  rangeProblem,
  readReserveOptions,
  reconState,
  reserveFromForm,
  reserveProblems,
  slotsPerDay,
  varianceEntries,
  webhookUrlProblem,
} from "./logic";
import { firstIntegrationTab, integrationTabs } from "./tabs";

describe("webhookUrlProblem", () => {
  it("accepts https and local http, refuses the rest", () => {
    expect(webhookUrlProblem("https://example.com/hook")).toBeNull();
    expect(webhookUrlProblem("http://localhost:9000/hook")).toBeNull();
    expect(webhookUrlProblem("")).toBe("required");
    expect(webhookUrlProblem("   ")).toBe("required");
    expect(webhookUrlProblem("example.com")).toBe("invalid");
    expect(webhookUrlProblem("http://example.com/hook")).toBe("https");
    expect(webhookUrlProblem("ftp://example.com")).toBe("invalid");
  });
});

describe("secrets", () => {
  it("masks a key down to its prefix", () => {
    const masked = maskedKey("ab12cd34");
    expect(masked.startsWith("ok_ab12cd34_")).toBe(true);
    expect(masked).not.toMatch(/[A-Za-z0-9]{20}/);
  });

  it("maps API values onto message keys without dots or colons", () => {
    expect(msgKey("check.closed")).toBe("check_closed");
    expect(msgKey("menu:read")).toBe("menu_read");
    expect(msgKey("menu.item_availability_changed")).toBe("menu_item_availability_changed");
  });

  it("derives a key's state from revocation and expiry", () => {
    const now = new Date("2026-10-05T12:00:00Z");
    expect(apiKeyState({ revoked_at: null, expires_at: null }, now)).toBe("active");
    expect(apiKeyState({ revoked_at: null, expires_at: "2026-10-06T00:00:00Z" }, now)).toBe("active");
    expect(apiKeyState({ revoked_at: null, expires_at: "2026-10-05T11:00:00Z" }, now)).toBe("expired");
    expect(apiKeyState({ revoked_at: "2026-10-01T00:00:00Z", expires_at: "2026-12-01T00:00:00Z" }, now)).toBe(
      "revoked",
    );
  });
});

describe("account mapping", () => {
  const rows = [
    { key: "tax", title: "Tax", account_id: "a1", account_name: "Sales tax" },
    { key: "tips", title: "Tips", account_id: "", account_name: "" },
    { key: "cogs", title: "COGS", account_id: "a3", account_name: "COGS" },
  ];

  it("counts mapped lines", () => {
    expect(mappingProgress(rows)).toEqual({ mapped: 2, total: 3 });
    expect(mappingProgress([])).toEqual({ mapped: 0, total: 0 });
  });

  it("sends only what changed, including clearing an account", () => {
    expect(changedMapping(rows, {})).toEqual([]);
    expect(changedMapping(rows, { tax: "a1" })).toEqual([]);
    expect(changedMapping(rows, { tips: "a2", cogs: "", tax: "a1" })).toEqual([
      { key: "tips", account_id: "a2" },
      { key: "cogs", account_id: "" },
    ]);
  });
});

describe("reconciliation", () => {
  it("classifies each day", () => {
    expect(reconState({ status: "synced", matched: true, variance: {} })).toBe("matched");
    expect(reconState({ status: "synced", matched: false, variance: { tax: 100 } })).toBe("variance");
    expect(reconState({ status: "not_synced", matched: false, variance: {} })).toBe("not_synced");
    expect(reconState({ status: "failed", matched: false, variance: {} })).toBe("failed");
    expect(reconState({ status: "blocked", matched: false, variance: {} })).toBe("failed");
  });

  it("lists only non-zero variances", () => {
    expect(varianceEntries({ net_sales: 0, tax: -250, tips: 0, refunds: 1200 })).toEqual([
      ["tax", -250],
      ["refunds", 1200],
    ]);
  });

  it("does day arithmetic without zones", () => {
    expect(addDays("2026-10-01", -1)).toBe("2026-09-30");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(firstOfMonth("2026-10-17")).toBe("2026-10-01");
  });

  it("validates the range like the server does", () => {
    expect(rangeProblem("2026-10-01", "2026-10-31")).toBeNull();
    expect(rangeProblem("2026-10-01", "2026-11-01")).toBe("long");
    expect(rangeProblem("2026-10-05", "2026-10-01")).toBe("order");
    expect(rangeProblem("", "2026-10-01")).toBe("invalid");
    expect(rangeProblem("2026-13-01", "2026-13-02")).toBe("invalid");
  });
});

describe("Google Reserve options", () => {
  const ok = {
    slot_minutes: "30",
    service_start: "17:00",
    service_end: "22:00",
    max_party_size: "8",
    lead_minutes: "60",
    horizon_days: "30",
  };

  it("accepts the defaults and converts to numbers", () => {
    expect(reserveProblems(ok)).toEqual({});
    expect(reserveFromForm(ok)).toEqual({
      slot_minutes: 30,
      service_start: "17:00",
      service_end: "22:00",
      max_party_size: 8,
      lead_minutes: 60,
      horizon_days: 30,
    });
  });

  it("flags non-positive and non-numeric values", () => {
    expect(reserveProblems({ ...ok, max_party_size: "0" }).max_party_size).toBe("positive");
    expect(reserveProblems({ ...ok, lead_minutes: "" }).lead_minutes).toBe("positive");
    expect(reserveProblems({ ...ok, horizon_days: "1.5" }).horizon_days).toBe("positive");
  });

  it("requires a slot step that is a multiple of 5 and at most 240", () => {
    expect(reserveProblems({ ...ok, slot_minutes: "7" }).slot_minutes).toBe("step");
    expect(reserveProblems({ ...ok, slot_minutes: "245" }).slot_minutes).toBe("step");
    expect(reserveProblems({ ...ok, slot_minutes: "240" }).slot_minutes).toBeUndefined();
  });

  it("requires service to end after it starts", () => {
    expect(reserveProblems({ ...ok, service_end: "17:00" }).service_end).toBe("span");
    expect(reserveProblems({ ...ok, service_end: "16:00" }).service_end).toBe("span");
    expect(reserveProblems({ ...ok, service_start: "25:00" }).service_start).toBe("time");
    expect(reserveProblems({ ...ok, service_end: "" }).service_end).toBe("time");
  });

  it("falls back to defaults for missing or malformed saved options", () => {
    expect(readReserveOptions({})).toMatchObject({ slot_minutes: 30, service_start: "17:00", horizon_days: 30 });
    expect(readReserveOptions({ slot_minutes: "x", max_party_size: 12, service_start: "18:30:00" })).toMatchObject({
      slot_minutes: 30,
      max_party_size: 12,
      service_start: "18:30",
    });
    expect(readReserveOptions(undefined).service_end).toBe("22:00");
  });

  it("counts the times offered in a day", () => {
    expect(slotsPerDay({ slot_minutes: 30, service_start: "17:00", service_end: "22:00" })).toBe(10);
    expect(slotsPerDay({ slot_minutes: 45, service_start: "17:00", service_end: "22:00" })).toBe(7);
    expect(slotsPerDay({ slot_minutes: 30, service_start: "22:00", service_end: "17:00" })).toBe(0);
  });
});

describe("integration tabs", () => {
  it("shows each tab only to people whose API would answer", () => {
    expect(integrationTabs([]).map((t) => t.slug)).toEqual([]);
    expect(integrationTabs(["accounting.view"]).map((t) => t.slug)).toEqual(["accounting", "reconciliation"]);
    expect(integrationTabs(["partners.view"]).map((t) => t.slug)).toEqual([
      "delivery",
      "orders",
      "failures",
      "reserve",
    ]);
    expect(integrationTabs(["api.manage", "partners.view"]).map((t) => t.slug)).toEqual([
      "api",
      "webhooks",
      "delivery",
      "orders",
      "failures",
      "reserve",
    ]);
  });

  it("lands on the first tab a person may open", () => {
    expect(firstIntegrationTab([])).toBeNull();
    expect(firstIntegrationTab(["partners.view"])).toBe("delivery");
    expect(firstIntegrationTab(["api.manage"])).toBe("api");
  });
});
