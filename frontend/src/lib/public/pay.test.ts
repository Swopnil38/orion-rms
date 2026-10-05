import { describe, expect, it } from "vitest";

import { chargeTotal, evenShare, paymentAmount, percentLabel, tipForShare } from "./pay";

describe("pay at the table (FOH-06)", () => {
  it("quotes the largest even share so it never under-quotes", () => {
    expect(evenShare(1000, 2)).toBe(500);
    expect(evenShare(1000, 3)).toBe(334);
    expect(evenShare(1, 2)).toBe(1);
    expect(evenShare(1000, 99)).toBe(50); // capped at 20 ways
    expect(evenShare(1000, 1)).toBe(500); // at least two
  });

  it("pays everything or a share, never more than is due", () => {
    expect(paymentAmount(1000, { mode: "all", ways: 3 })).toBe(1000);
    expect(paymentAmount(1000, { mode: "split", ways: 4 })).toBe(250);
    expect(paymentAmount(1, { mode: "split", ways: 5 })).toBe(1);
    expect(paymentAmount(0, { mode: "split", ways: 5 })).toBe(0);
  });

  it("scales the tip to the share being paid", () => {
    expect(tipForShare(300, 1000, 1000)).toBe(300);
    expect(tipForShare(300, 500, 1000)).toBe(150);
    expect(tipForShare(100, 334, 1000)).toBe(33);
    expect(tipForShare(0, 500, 1000)).toBe(0);
    expect(tipForShare(300, 500, 0)).toBe(0);
  });

  it("totals the charge as integer minor units", () => {
    expect(chargeTotal(2500, 450)).toBe(2950);
  });

  it("labels tip percentages", () => {
    expect(percentLabel(1500)).toBe("15%");
    expect(percentLabel(1250)).toBe("12.5%");
  });
});
