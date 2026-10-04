import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { allocate, divRoundHalfUp, price, type LineOut } from "./pricing";

interface Fixture {
  name: string;
  lines: { key: string; gross: number; tax_rate_bp: number }[];
  discounts: { kind: string; value: number; line_key?: string | null; comp?: boolean }[];
  prices_include_tax?: boolean;
  service_charge_bp?: number;
  service_charge_taxable?: boolean;
  expect: Record<string, unknown> & { lines?: Record<string, Record<string, number>> };
}

// The same fixtures the backend pricing tests use, so the offline estimate can't drift.
const FIXTURES = JSON.parse(
  readFileSync(
    resolve(process.cwd(), "../backend/apps/orders/tests/fixtures/pricing.json"),
    "utf8",
  ),
) as Fixture[];

const LINE_FIELDS: Record<string, keyof LineOut> = {
  gross: "gross",
  discount: "discount",
  service_charge: "serviceCharge",
  tax: "tax",
  total: "total",
};

describe("POS-06 / POS-09 offline estimate matches the server pricing fixtures", () => {
  it.each(FIXTURES.map((f) => [f.name, f] as const))("%s", (_name, f) => {
    const result = price(
      f.lines.map((l) => ({ key: l.key, gross: l.gross, taxRateBp: l.tax_rate_bp })),
      f.discounts.map((d) => ({ kind: d.kind, value: d.value, lineKey: d.line_key ?? null, comp: d.comp ?? false })),
      {
        pricesIncludeTax: f.prices_include_tax ?? false,
        serviceChargeBp: f.service_charge_bp ?? 0,
        serviceChargeTaxable: f.service_charge_taxable ?? false,
      },
    );
    const e = f.expect;
    const top: Record<string, number> = {
      subtotal: result.subtotal,
      discount_total: result.discountTotal,
      service_charge_total: result.serviceChargeTotal,
      tax_total: result.taxTotal,
      total: result.total,
    };
    for (const key of Object.keys(top)) if (key in e) expect(top[key], key).toBe(e[key]);
    if (e.discount_amounts) expect(result.discountAmounts).toEqual(e.discount_amounts);
    for (const [lineKey, fields] of Object.entries(e.lines ?? {})) {
      for (const [field, value] of Object.entries(fields)) {
        expect(result.lines[lineKey]![LINE_FIELDS[field]!], `${lineKey}.${field}`).toBe(value);
      }
    }
    expect(result.total).toBe(Object.values(result.lines).reduce((s, l) => s + l.total, 0));
  });

  it("allocates so parts sum exactly", () => {
    for (const [amount, weights] of [
      [100, [1, 1, 1]],
      [1, [5, 5]],
      [999, [3, 0, 7]],
      [0, [1, 2]],
      [7, [0, 0]],
      [-10, [1, 2]],
    ] as const) {
      const parts = allocate(amount, [...weights]);
      expect(parts.reduce((a, b) => a + b, 0)).toBe(weights.some((w) => w > 0) ? amount : 0);
      weights.forEach((w, i) => w === 0 && expect(parts[i]).toBe(0));
    }
  });

  it("rounds half away from zero and rejects floats", () => {
    expect(divRoundHalfUp(5, 10)).toBe(1);
    expect(divRoundHalfUp(4, 10)).toBe(0);
    expect(divRoundHalfUp(-5, 10)).toBe(-1);
    expect(() => divRoundHalfUp(1.5, 10)).toThrow(TypeError);
  });
});
