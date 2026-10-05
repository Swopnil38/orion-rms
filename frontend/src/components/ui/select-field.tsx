"use client";

import { CaretDownIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { forwardRef, useId, type SelectHTMLAttributes } from "react";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

export interface SelectFieldOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectFieldProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "children"> {
  label: string;
  options: readonly SelectFieldOption[];
  /** Shown as the first, empty option (value ""). */
  placeholder?: string;
  helper?: string;
  error?: string;
  /** Visually hide the label (it stays the accessible name), for table cells. */
  hideLabel?: boolean;
}

/** Labelled native select, styled like Input (Design System §4.2). Native for keyboard + mobile. */
export const SelectField = forwardRef<HTMLSelectElement, SelectFieldProps>(function SelectField(
  { label, options, placeholder, helper, error, hideLabel = false, className, id, ...props },
  ref,
) {
  const density = useDensity();
  const generatedId = useId();
  const selectId = id ?? generatedId;
  const describedBy = error || helper ? `${selectId}-desc` : undefined;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={selectId} className={cn("text-label font-medium text-text", hideLabel && "sr-only")}>
        {label}
      </label>
      <div className="relative">
        <select
          ref={ref}
          id={selectId}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          className={cn(
            "w-full appearance-none rounded-sm border bg-surface pr-9 pl-3 text-text",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
            "disabled:opacity-50",
            density === "touch" ? "h-14 text-body-touch" : "h-10 text-body",
            error ? "border-danger" : "border-border-strong",
            className,
          )}
          {...props}
        >
          {placeholder !== undefined ? <option value="">{placeholder}</option> : null}
          {options.map((option) => (
            <option key={option.value} value={option.value} disabled={option.disabled}>
              {option.label}
            </option>
          ))}
        </select>
        <CaretDownIcon
          aria-hidden
          className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-muted"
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
