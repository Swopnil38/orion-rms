import { describe, expect, it } from "vitest";

import { expenseBody, monthEnd, periodError, presetOf, presetPeriod, varianceTone, type ExpenseDraft } from "./period";

describe("period presets (FIN-04, FIN-05)", () => {
  it("month to date runs from the 1st to today", () => {
    expect(presetPeriod("month", "2026-10-17")).toEqual({ start: "2026-10-01", end: "2026-10-17" });
  });

  it("last month is the whole previous month, across a year boundary", () => {
    expect(presetPeriod("lastMonth", "2026-01-09")).toEqual({ start: "2025-12-01", end: "2025-12-31" });
    expect(presetPeriod("lastMonth", "2024-03-02")).toEqual({ start: "2024-02-01", end: "2024-02-29" });
  });

  it("last 30 days includes today", () => {
    expect(presetPeriod("last30", "2026-10-30")).toEqual({ start: "2026-10-01", end: "2026-10-30" });
  });

  it("finds which preset a period matches", () => {
    expect(presetOf({ start: "2026-10-01", end: "2026-10-17" }, "2026-10-17")).toBe("month");
    expect(presetOf({ start: "2026-10-02", end: "2026-10-17" }, "2026-10-17")).toBe("custom");
  });

  it("knows the last day of a month", () => {
    expect(monthEnd("2026-02-10")).toBe("2026-02-28");
    expect(monthEnd("2026-12-01")).toBe("2026-12-31");
  });

  it("rejects ranges the server would refuse", () => {
    expect(periodError({ start: "2026-10-02", end: "2026-10-01" })).toBe("order");
    expect(periodError({ start: "", end: "2026-10-01" })).toBe("missing");
    expect(periodError({ start: "2025-01-01", end: "2026-01-02" })).toBe("tooLong");
    expect(periodError({ start: "2025-01-01", end: "2026-01-01" })).toBeNull();
  });
});

describe("variance tone", () => {
  it("flags actual cost running over the recipe", () => {
    expect(varianceTone(350)).toBe("danger");
    expect(varianceTone(120)).toBe("warning");
    expect(varianceTone(0)).toBe("neutral");
    expect(varianceTone(null)).toBe("neutral");
    expect(varianceTone(-80)).toBe("success");
  });
});

describe("expense form (FIN-05)", () => {
  const base: ExpenseDraft = {
    category: "rent",
    amount: "4,500.50",
    mode: "month",
    month: "2026-10",
    start: "",
    end: "",
    note: " October rent ",
  };

  it("turns typed money into integer cents with no float", () => {
    const result = expenseBody(base, "USD");
    expect(result.body).toEqual({
      category: "rent",
      amount: { amount: 450050, currency: "USD" },
      note: "October rent",
      month: "2026-10",
    });
  });

  it("accepts a date range instead of a month", () => {
    const result = expenseBody(
      { ...base, mode: "range", start: "2026-10-01", end: "2026-10-14", amount: "0.07" },
      "USD",
    );
    expect(result.body).toMatchObject({ amount: { amount: 7 }, period_start: "2026-10-01", period_end: "2026-10-14" });
    expect(result.body).not.toHaveProperty("month");
  });

  it("explains what is wrong", () => {
    expect(expenseBody({ ...base, amount: "" }, "USD").errors).toEqual({ amount: "required" });
    expect(expenseBody({ ...base, amount: "12.345" }, "USD").errors).toEqual({ amount: "invalid" });
    expect(expenseBody({ ...base, amount: "0" }, "USD").errors).toEqual({ amount: "invalid" });
    expect(expenseBody({ ...base, month: "" }, "USD").errors).toEqual({ month: "required" });
    expect(expenseBody({ ...base, mode: "range", start: "2026-10-05", end: "2026-10-01" }, "USD").errors).toEqual({
      end: "order",
    });
  });
});
