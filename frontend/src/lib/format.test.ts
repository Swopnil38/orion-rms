import { describe, expect, it } from "vitest";

import { formatMoney, formatTimer } from "./format";

describe("formatMoney", () => {
  it("formats integer minor units in the location currency", () => {
    expect(formatMoney({ amount: 1250, currency: "USD" }, "en-US")).toBe("$12.50");
    expect(formatMoney({ amount: 0, currency: "USD" }, "en-US")).toBe("$0.00");
    expect(formatMoney({ amount: -505, currency: "USD" }, "en-US")).toBe("-$5.05");
    expect(formatMoney({ amount: 1250, currency: "JPY" }, "en-US")).toBe("¥1,250");
  });
});

describe("formatTimer", () => {
  it("uses mm:ss under an hour and h:mm above", () => {
    expect(formatTimer(0)).toBe("00:00");
    expect(formatTimer(605)).toBe("10:05");
    expect(formatTimer(3600 + 120)).toBe("1:02");
  });
});
