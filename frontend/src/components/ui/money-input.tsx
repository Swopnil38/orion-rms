"use client";

import { WarningCircleIcon } from "@phosphor-icons/react";
import { forwardRef, useId, type InputHTMLAttributes } from "react";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

export interface MoneyInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "inputMode"> {
  label: string;
  /** Currency symbol shown as a prefix, e.g. "$". */
  symbol: string;
  helper?: string;
  error?: string;
  hideLabel?: boolean;
}

/**
 * Money text field with a currency prefix and a decimal keypad on touch (Design System §4.2).
 * It holds text; parse with ``parseMoneyInput`` to get integer minor units.
 */
export const MoneyInput = forwardRef<HTMLInputElement, MoneyInputProps>(function MoneyInput(
  { label, symbol, helper, error, hideLabel = false, className, id, ...props },
  ref,
) {
  const density = useDensity();
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const describedBy = error || helper ? `${inputId}-desc` : undefined;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={inputId} className={cn("text-label font-medium text-text", hideLabel && "sr-only")}>
        {label}
      </label>
      <div
        className={cn(
          "flex items-center rounded-sm border bg-surface focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-focus",
          density === "touch" ? "h-14 text-body-touch" : "h-10 text-body",
          error ? "border-danger" : "border-border-strong",
        )}
      >
        <span aria-hidden className="pl-3 text-muted">
          {symbol}
        </span>
        <input
          ref={ref}
          id={inputId}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          className={cn(
            "tabular h-full w-full min-w-0 rounded-sm bg-transparent pr-3 pl-1 text-text outline-none disabled:opacity-50",
            className,
          )}
          {...props}
        />
      </div>
      {error ? (
        <p id={describedBy} className="flex items-center gap-1 text-caption text-danger">
          <WarningCircleIcon aria-hidden className="size-4 shrink-0" />
          {error}
        </p>
      ) : helper ? (
        <p id={describedBy} className="text-caption text-muted">
          {helper}
        </p>
      ) : null}
    </div>
  );
});

/** The currency symbol for a currency in a locale ("USD", "en-US" → "$"). */
export function currencySymbol(currency: string, locale: string): string {
  const part = new Intl.NumberFormat(locale, { style: "currency", currency })
    .formatToParts(0)
    .find((p) => p.type === "currency");
  return part?.value ?? currency;
}
