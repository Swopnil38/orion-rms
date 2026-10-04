"use client";

import { forwardRef, useId, type SelectHTMLAttributes } from "react";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

export interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  helper?: string;
  error?: string;
  options: readonly { value: string; label: string }[];
}

/** Labelled native select styled like Input (Design System §4.2). */
export const SelectField = forwardRef<HTMLSelectElement, SelectFieldProps>(function SelectField(
  { label, helper, error, options, className, id, ...props },
  ref,
) {
  const density = useDensity();
  const generated = useId();
  const selectId = id ?? generated;
  const describedBy = error || helper ? `${selectId}-desc` : undefined;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={selectId} className="text-label font-medium text-text">
        {label}
      </label>
      <select
        ref={ref}
        id={selectId}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          "w-full rounded-sm border bg-surface px-3 text-text",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:opacity-50",
          density === "touch" ? "h-14 text-body-touch" : "h-10 text-body",
          error ? "border-danger" : "border-border-strong",
          className,
        )}
        {...props}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      {error ? (
        <p id={describedBy} className="text-caption text-danger">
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
