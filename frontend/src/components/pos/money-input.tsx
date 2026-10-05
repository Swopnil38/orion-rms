"use client";

import { useState } from "react";

import { Input } from "@/components/ui/input";
import { minorUnitDigits } from "@/lib/format";

/**
 * Parse what a person typed ("12", "12.5", "$12.50") into integer minor units without floats.
 * Returns null when it is not a valid non-negative amount.
 */
export function parseMinor(text: string, digits: number): number | null {
  const cleaned = text.replace(/[^\d.,]/g, "");
  if (!cleaned) return null;
  const match = cleaned.match(/^(\d*)(?:[.,](\d*))?$/);
  if (!match) return null;
  const whole = match[1] ?? "";
  const fraction = match[2] ?? "";
  if (!whole && !fraction) return null;
  if (fraction.length > digits) return null;
  const minor = Number(whole || "0") * 10 ** digits + Number((fraction + "0".repeat(digits)).slice(0, digits) || "0");
  return Number.isSafeInteger(minor) ? minor : null;
}

/** Minor units as an editable string ("1250" → "12.50"). */
export function formatMinorInput(amount: number, digits: number): string {
  if (digits === 0) return String(amount);
  const sign = amount < 0 ? "-" : "";
  const abs = Math.abs(amount);
  const whole = Math.floor(abs / 10 ** digits);
  const fraction = String(abs % 10 ** digits).padStart(digits, "0");
  return `${sign}${whole}.${fraction}`;
}

/** Money field: numeric keypad on touch, value in integer minor units (Design System §4.2). */
export function MoneyInput({
  label,
  value,
  onChange,
  currency,
  helper,
  error,
  invalidMessage,
  disabled,
  autoFocus,
  name,
}: {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
  currency: string;
  helper?: string;
  error?: string;
  invalidMessage: string;
  disabled?: boolean;
  autoFocus?: boolean;
  name?: string;
}) {
  const digits = minorUnitDigits(currency);
  const [text, setText] = useState(value === null ? "" : formatMinorInput(value, digits));
  const [invalid, setInvalid] = useState(false);
  const [seen, setSeen] = useState(value);

  // Follow outside changes (e.g. a split part was picked) without fighting the person typing.
  if (seen !== value) {
    setSeen(value);
    if (parseMinor(text, digits) !== value) setText(value === null ? "" : formatMinorInput(value, digits));
  }

  return (
    <Input
      label={label}
      name={name}
      inputMode="decimal"
      autoComplete="off"
      value={text}
      disabled={disabled}
      autoFocus={autoFocus}
      helper={helper}
      error={error ?? (invalid ? invalidMessage : undefined)}
      className="tabular"
      onChange={(e) => {
        setText(e.target.value);
        const parsed = parseMinor(e.target.value, digits);
        setInvalid(e.target.value.trim() !== "" && parsed === null);
        onChange(parsed);
      }}
    />
  );
}
