/**
 * Exact decimal helpers for quantities, costs and money typed by managers. The API sends
 * quantities and unit costs as decimal strings and money as integer minor units; nothing here
 * goes through a float (Architecture §5.1).
 */

import { minorUnitDigits } from "@/lib/format";

const DECIMAL = /^-?\d+(\.\d+)?$/;

/** Normalises user text ("1,5" stays invalid; " 12.50 " → "12.50"). */
function clean(text: string): string {
  return text.trim();
}

/** True when ``text`` is a plain decimal with at most ``maxFractionDigits`` decimals. */
export function isDecimal(
  text: string,
  { maxFractionDigits = 4, allowNegative = false }: { maxFractionDigits?: number; allowNegative?: boolean } = {},
): boolean {
  const value = clean(text);
  if (!DECIMAL.test(value)) return false;
  if (!allowNegative && value.startsWith("-")) return false;
  const fraction = value.split(".")[1] ?? "";
  return fraction.length <= maxFractionDigits;
}

/** Decimal string → bigint scaled by 10^scale (truncates extra digits; callers validate first). */
export function toScaled(text: string, scale: number): bigint {
  const value = clean(text);
  if (!DECIMAL.test(value)) throw new Error(`Not a decimal: ${text}`);
  const negative = value.startsWith("-");
  const [whole = "0", fraction = ""] = value.replace("-", "").split(".");
  const digits = BigInt(whole + fraction.padEnd(scale, "0").slice(0, scale));
  return negative ? -digits : digits;
}

/** bigint scaled by 10^scale → plain decimal string without trailing zeros. */
export function fromScaled(value: bigint, scale: number): string {
  const negative = value < BigInt(0);
  const digits = (negative ? -value : value).toString().padStart(scale + 1, "0");
  const whole = digits.slice(0, digits.length - scale);
  const fraction = digits.slice(digits.length - scale).replace(/0+$/, "");
  return `${negative ? "-" : ""}${whole}${fraction ? `.${fraction}` : ""}`;
}

/** Divide two scaled integers, rounding half away from zero (half-up for positive values). */
export function divRoundHalfUp(numerator: bigint, denominator: bigint): bigint {
  if (denominator === BigInt(0)) throw new Error("Division by zero");
  const negative = numerator < BigInt(0) !== denominator < BigInt(0);
  const n = numerator < BigInt(0) ? -numerator : numerator;
  const d = denominator < BigInt(0) ? -denominator : denominator;
  const q = (n * BigInt(2) + d) / (BigInt(2) * d);
  return negative ? -q : q;
}

const SCALE = 12;

/**
 * Cost in minor units of one recipe line: quantity ÷ yield × unit cost, half-up to a whole
 * minor unit. Mirrors ``selectors.plate_cost`` on the server.
 */
export function lineCostMinor(quantity: string, yieldFactor: string, unitCostMinor: string): number {
  const q = toScaled(quantity, SCALE);
  const y = toScaled(yieldFactor, SCALE);
  const c = toScaled(unitCostMinor, SCALE);
  if (y === BigInt(0)) return 0;
  // (q / y) × c at scale 0: q·c has scale 24, ÷ y (scale 12) leaves scale 12, ÷ 10^12 → minor units.
  return Number(divRoundHalfUp(q * c, y * BigInt(10) ** BigInt(SCALE)));
}

/** Food cost as basis points of price (plate 400 on price 1600 → 2500 = 25%). Null without a price. */
export function foodCostBp(plateCostMinor: number, priceMinor: number): number | null {
  if (priceMinor <= 0) return null;
  return Number(divRoundHalfUp(BigInt(plateCostMinor) * BigInt(10_000), BigInt(priceMinor)));
}

/**
 * Money text typed by a person ("12", "12.5", "12.50", "-0.75") → integer minor units for the
 * currency, or null when it is not a valid amount. No floats: digits are shifted as text.
 */
export function parseMoneyInput(
  text: string,
  currency: string,
  { allowNegative = false }: { allowNegative?: boolean } = {},
): number | null {
  const digits = minorUnitDigits(currency);
  const value = clean(text);
  if (value === "") return null;
  if (!isDecimal(value, { maxFractionDigits: digits, allowNegative })) return null;
  const scaled = toScaled(value, digits);
  if (scaled > BigInt(Number.MAX_SAFE_INTEGER) || scaled < -BigInt(Number.MAX_SAFE_INTEGER)) return null;
  return Number(scaled);
}

/** Integer minor units → the text a money input shows ("1250" USD → "12.50"). */
export function formatMinorForInput(amount: number, currency: string): string {
  const digits = minorUnitDigits(currency);
  const negative = amount < 0;
  const raw = Math.abs(Math.trunc(amount))
    .toString()
    .padStart(digits + 1, "0");
  const whole = raw.slice(0, raw.length - digits);
  const fraction = digits ? `.${raw.slice(raw.length - digits)}` : "";
  return `${negative ? "-" : ""}${whole}${fraction}`;
}

/** Basis points → percent text for inputs (825 → "8.25"). */
export function bpToPercentText(bp: number): string {
  return formatMinorForInput(bp, "USD");
}

/** Percent text → basis points ("8.25" → 825), or null when invalid. */
export function percentTextToBp(text: string): number | null {
  return parseMoneyInput(text, "USD");
}

/** Quantity text for display: "1000.0000" → "1,000"; "0.5000" → "0.5". */
export function formatQuantity(text: string, locale: string, maxFractionDigits = 3): string {
  const value = clean(text);
  if (!DECIMAL.test(value)) return text;
  return new Intl.NumberFormat(locale, { maximumFractionDigits: maxFractionDigits }).format(
    value as Intl.StringNumericLiteral,
  );
}

/**
 * A unit cost in minor units per base unit ("1.600000" cents per gram) as money in the major
 * unit with enough precision to be useful ("$0.016").
 */
export function formatUnitCost(costMinor: string, currency: string, locale: string): string {
  const value = clean(costMinor);
  if (!DECIMAL.test(value)) return costMinor;
  const digits = minorUnitDigits(currency);
  const major = fromScaled(toScaled(value, 12), 12 + digits);
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits + 3,
  }).format(major as Intl.StringNumericLiteral);
}

/** Subtract two decimal strings exactly (used for "still to receive"). Never below zero when clamp. */
export function subtractDecimal(a: string, b: string, { clamp = false }: { clamp?: boolean } = {}): string {
  const diff = toScaled(a, SCALE) - toScaled(b, SCALE);
  return fromScaled(clamp && diff < BigInt(0) ? BigInt(0) : diff, SCALE);
}

/** Basis points as a locale percent ("2500" → "25%", 825 → "8.25%"). */
export function formatBpPercent(bp: number, locale: string, maxFractionDigits = 2): string {
  return new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: maxFractionDigits }).format(
    fromScaled(BigInt(Math.trunc(bp)), 4) as Intl.StringNumericLiteral,
  );
}
