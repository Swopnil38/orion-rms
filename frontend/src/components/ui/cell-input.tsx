"use client";

import { forwardRef, useId, type InputHTMLAttributes, type ReactNode } from "react";

import { cn } from "@/lib/cn";

export interface CellInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "prefix"> {
  /** Accessible name; visually hidden because the column header says it. */
  label: string;
  error?: string;
  /** Text before the value inside the field, e.g. a currency symbol. */
  leading?: ReactNode;
  /** Text after the value, e.g. a unit. */
  suffix?: ReactNode;
}

/** Compact input for editable table cells (desk data entry), with an inline error. */
export const CellInput = forwardRef<HTMLInputElement, CellInputProps>(function CellInput(
  { label, error, leading, suffix, className, id, ...props },
  ref,
) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const errorId = error ? `${inputId}-err` : undefined;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={inputId} className="sr-only">
        {label}
      </label>
      <div
        className={cn(
          "flex h-10 items-center rounded-sm border bg-surface text-body focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-focus",
          error ? "border-danger" : "border-border-strong",
        )}
      >
        {leading ? (
          <span aria-hidden className="pl-3 text-muted">
            {leading}
          </span>
        ) : null}
        <input
          ref={ref}
          id={inputId}
          aria-invalid={error ? true : undefined}
          aria-describedby={errorId}
          className={cn(
            "tabular h-full w-full min-w-0 rounded-sm bg-transparent px-2 text-text outline-none disabled:opacity-50",
            className,
          )}
          {...props}
        />
        {suffix ? <span className="pr-3 text-label whitespace-nowrap text-muted">{suffix}</span> : null}
      </div>
      {error ? (
        <p id={errorId} className="text-caption text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
});
