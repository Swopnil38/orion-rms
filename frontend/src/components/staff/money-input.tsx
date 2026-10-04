"use client";

import { forwardRef } from "react";

import { Input, type InputProps } from "@/components/ui/input";
import { minorUnitDigits } from "@/lib/format";

/**
 * Parses what someone typed ("12", "12.5", "1,234.50") into integer minor units without ever
 * going through a float. Returns null for anything that is not a plain non-negative amount or
 * that has more decimals than the currency allows.
 */
export function parseMoneyInput(text: string, currency: string): number | null {
  return parseScaled(text, minorUnitDigits(currency));
}

/**
 * A non-negative decimal as an integer scaled by 10^digits ("1.5" with 4 digits → 15000),
 * by string arithmetic. Used for money and for basis-point multipliers.
 */
export function parseScaled(text: string, digits: number): number | null {
  const cleaned = text.trim().replace(/,/g, "");
  const pattern = digits > 0 ? new RegExp(`^(\\d+)(?:\\.(\\d{0,${digits}}))?$`) : /^(\d+)$/;
  const match = pattern.exec(cleaned);
  if (!match) return null;
  const whole = match[1].replace(/^0+(?=\d)/, "");
  const fraction = (match[2] ?? "").padEnd(digits, "0");
  const minor = Number(whole + fraction);
  return Number.isSafeInteger(minor) ? minor : null;
}

/** The inverse of ``parseScaled`` without trailing zeros (15000 with 4 digits → "1.5"). */
export function formatScaled(value: number, digits: number): string {
  if (digits === 0) return String(Math.trunc(value));
  const s = String(Math.abs(Math.trunc(value))).padStart(digits + 1, "0");
  const fraction = s.slice(-digits).replace(/0+$/, "");
  return `${value < 0 ? "-" : ""}${s.slice(0, -digits)}${fraction ? `.${fraction}` : ""}`;
}

/** Minor units as an editable plain decimal ("1250" → "12.50"), no grouping or symbol. */
export function formatMinorForInput(amount: number, currency: string): string {
  const digits = minorUnitDigits(currency);
  const sign = amount < 0 ? "-" : "";
  const abs = String(Math.abs(Math.trunc(amount))).padStart(digits + 1, "0");
  if (digits === 0) return sign + abs;
  return `${sign}${abs.slice(0, -digits)}.${abs.slice(-digits)}`;
}

/** Text input for money with the currency code as prefix (Design System §4.2). */
export const MoneyInput = forwardRef<HTMLInputElement, InputProps & { currency: string }>(function MoneyInput(
  { currency, label, ...props },
  ref,
) {
  return <Input ref={ref} label={`${label} (${currency})`} inputMode="decimal" autoComplete="off" {...props} />;
});
