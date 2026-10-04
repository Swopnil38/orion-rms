"use client";

import { WarningCircleIcon } from "@phosphor-icons/react";
import { forwardRef, useId, type InputHTMLAttributes } from "react";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  helper?: string;
  error?: string;
}

/** Labelled text input with helper and error text (Design System §4.2). */
export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { label, helper, error, className, id, ...props },
  ref,
) {
  const density = useDensity();
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const describedBy = error || helper ? `${inputId}-desc` : undefined;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={inputId} className="text-label font-medium text-text">
        {label}
      </label>
      <input
        ref={ref}
        id={inputId}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          "w-full rounded-sm border bg-surface px-3 text-text placeholder:text-subtle",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
          "disabled:opacity-50",
          density === "touch" ? "h-14 text-body-touch" : "h-10 text-body",
          error ? "border-danger" : "border-border-strong",
          className,
        )}
        {...props}
      />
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
