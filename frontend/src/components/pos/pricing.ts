/**
 * Display-only estimate of check totals while changes are still in the offline outbox (POS-09).
 *
 * This mirrors `backend/apps/orders/pricing.py` exactly (integer minor units, half-up per line)
 * and is tested against the same JSON fixtures. The server always re-prices: nothing computed
 * here is ever sent as a price, and the screen marks these totals as estimated until synced.
 */

const BP = 10_000;

export interface LineIn {
  key: string;
  gross: number;
  taxRateBp: number;
}

export interface DiscountIn {
  kind: "percent" | "amount" | string;
  value: number;
  lineKey: string | null;
  comp: boolean;
}

export interface LineOut {
  key: string;
  gross: number;
  discount: number;
  serviceCharge: number;
  tax: number;
  total: number;
}

export interface CheckTotals {
  lines: Record<string, LineOut>;
  discountAmounts: number[];
  subtotal: number;
  discountTotal: number;
  serviceChargeTotal: number;
  taxTotal: number;
  total: number;
}

function assertInt(...values: number[]) {
  for (const v of values) if (!Number.isInteger(v)) throw new TypeError("Money must be integer minor units.");
}

/** numerator ÷ denominator rounded half away from zero (Python ROUND_HALF_UP). */
export function divRoundHalfUp(numerator: number, denominator: number): number {
  assertInt(numerator, denominator);
  if (denominator === 0) throw new RangeError("Division by zero.");
  const sign = Math.sign(numerator) * Math.sign(denominator);
  const n = Math.abs(numerator);
  const d = Math.abs(denominator);
  return sign * Math.floor((2 * n + d) / (2 * d));
}

/** ``basisPoints`` of ``amount`` (1% = 100 bp), rounded half-up. */
export function percentOf(amount: number, basisPoints: number): number {
  return divRoundHalfUp(amount * basisPoints, BP);
}

/** Split ``amount`` by ``weights`` so the parts sum exactly (largest remainder). */
export function allocate(amount: number, weights: number[]): number[] {
  assertInt(amount, ...weights);
  const total = weights.reduce((a, b) => a + b, 0);
  if (amount === 0 || total <= 0) return weights.map(() => 0);
  const parts = weights.map((w) => Math.trunc((amount * w) / total));
  // Fractional remainders compared as numerators over the same denominator.
  const remainders = weights.map((w, i) => amount * w - parts[i]! * total);
  let left = amount - parts.reduce((a, b) => a + b, 0);
  const order = weights
    .map((w, i) => i)
    .sort((a, b) => {
      const byRemainder = remainders[b]! - remainders[a]!;
      return byRemainder !== 0 ? byRemainder : weights[b]! - weights[a]!;
    });
  const step = left > 0 ? 1 : -1;
  for (const i of order) {
    if (left === 0) break;
    parts[i]! += step;
    left -= step;
  }
  return parts;
}

export function price(
  lines: LineIn[],
  discounts: DiscountIn[],
  options: { pricesIncludeTax?: boolean; serviceChargeBp?: number; serviceChargeTaxable?: boolean } = {},
): CheckTotals {
  const { pricesIncludeTax = false, serviceChargeBp = 0, serviceChargeTaxable = false } = options;
  const out: Record<string, LineOut> = {};
  const rates: Record<string, number> = {};
  for (const ln of lines) {
    assertInt(ln.gross, ln.taxRateBp);
    out[ln.key] = { key: ln.key, gross: ln.gross, discount: 0, serviceCharge: 0, tax: 0, total: 0 };
    rates[ln.key] = ln.taxRateBp;
  }
  const net = (l: LineOut) => l.gross - l.discount;
  const amounts = discounts.map(() => 0);
  const keys = Object.keys(out);

  // 1. Item discounts and comps.
  discounts.forEach((d, i) => {
    if (d.lineKey === null || !(d.lineKey in out)) return;
    const line = out[d.lineKey]!;
    let amount: number;
    if (d.comp) amount = net(line);
    else if (d.kind === "percent") amount = Math.min(percentOf(net(line), d.value), net(line));
    else amount = Math.min(d.value, net(line));
    line.discount += amount;
    amounts[i] = amount;
  });

  // 2. Check discounts.
  discounts.forEach((d, i) => {
    if (d.lineKey !== null) return;
    let parts: number[];
    if (d.kind === "percent" || d.comp) {
      const bp = d.comp ? BP : Math.min(d.value, BP);
      parts = keys.map((k) => Math.min(percentOf(net(out[k]!), bp), net(out[k]!)));
    } else {
      const remaining = keys.reduce((sum, k) => sum + net(out[k]!), 0);
      parts = allocate(
        Math.min(d.value, remaining),
        keys.map((k) => net(out[k]!)),
      );
    }
    keys.forEach((k, j) => {
      out[k]!.discount += parts[j]!;
    });
    amounts[i] = parts.reduce((a, b) => a + b, 0);
  });

  // 3. Service charge on the discounted subtotal.
  const netTotal = keys.reduce((sum, k) => sum + net(out[k]!), 0);
  const scTotal = serviceChargeBp ? percentOf(netTotal, serviceChargeBp) : 0;
  const scParts = allocate(
    scTotal,
    keys.map((k) => net(out[k]!)),
  );
  keys.forEach((k, j) => {
    out[k]!.serviceCharge = scParts[j]!;
  });

  // 4. Tax per line, rounded half-up per line.
  for (const k of keys) {
    const line = out[k]!;
    const base = net(line) + (serviceChargeTaxable ? line.serviceCharge : 0);
    const rate = rates[k]!;
    if (rate === 0 || base === 0) line.tax = 0;
    else if (pricesIncludeTax) line.tax = base - divRoundHalfUp(base * BP, BP + rate);
    else line.tax = percentOf(base, rate);
    line.total = net(line) + line.serviceCharge + (pricesIncludeTax ? 0 : line.tax);
  }

  const sum = (pick: (l: LineOut) => number) => keys.reduce((s, k) => s + pick(out[k]!), 0);
  return {
    lines: out,
    discountAmounts: amounts,
    subtotal: sum((l) => l.gross),
    discountTotal: sum((l) => l.discount),
    serviceChargeTotal: scTotal,
    taxTotal: sum((l) => l.tax),
    total: sum((l) => l.total),
  };
}
