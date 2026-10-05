import { describe, expect, it } from "vitest";

import { chargeCap, settlementError, utilizationBp } from "./house-math";

const money = (amount: number) => ({ amount, currency: "USD" });

describe("house account charge cap (POS-04)", () => {
  it("never offers more than the check owes or the credit left", () => {
    expect(chargeCap(5000, { available_credit: money(2000) })).toBe(2000);
    expect(chargeCap(1500, { available_credit: money(2000) })).toBe(1500);
    expect(chargeCap(1500, { available_credit: money(0) })).toBe(0);
  });

  it("falls back to the check balance when credit is not visible to this user", () => {
    expect(chargeCap(1500, { available_credit: null })).toBe(1500);
    expect(chargeCap(1500, undefined)).toBe(1500);
  });

  it("is zero for a check already paid or overpaid", () => {
    expect(chargeCap(-200, { available_credit: money(500) })).toBe(0);
  });
});

describe("house account utilization", () => {
  it("is balance over limit in basis points, capped at 100%", () => {
    expect(utilizationBp({ balance: money(2500), credit_limit: money(10000) })).toBe(2500);
    expect(utilizationBp({ balance: money(12000), credit_limit: money(10000) })).toBe(10000);
    expect(utilizationBp({ balance: money(0), credit_limit: money(0) })).toBe(0);
  });
});

describe("house settlement", () => {
  it("cannot exceed what the account owes", () => {
    expect(settlementError(null, 5000)).toBe("invalid");
    expect(settlementError(0, 5000)).toBe("invalid");
    expect(settlementError(5001, 5000)).toBe("tooMuch");
    expect(settlementError(5000, 5000)).toBeNull();
  });
});
