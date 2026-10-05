"use client";

import { MinusIcon, PlusIcon } from "@phosphor-icons/react";
import { useId, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

/** Small form fields that match Input (Design System §4.2) for the floor, booking and guest forms. */

const control = (touch: boolean, error?: string) =>
  cn(
    "w-full rounded-sm border bg-surface px-3 text-text",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:opacity-50",
    touch ? "h-14 text-body-touch" : "h-10 text-body",
    error ? "border-danger" : "border-border-strong",
  );

function Described({ id, error, helper }: { id: string; error?: string; helper?: string }) {
  if (error)
    return (
      <p id={id} className="text-caption text-danger">
        {error}
      </p>
    );
  if (helper)
    return (
      <p id={id} className="text-caption text-muted">
        {helper}
      </p>
    );
  return null;
}

export function SelectField({
  label,
  error,
  helper,
  children,
  className,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string; error?: string; helper?: string; children: ReactNode }) {
  const id = useId();
  const touch = useDensity() === "touch";
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label htmlFor={id} className="text-label font-medium">
        {label}
      </label>
      <select
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={error || helper ? `${id}-d` : undefined}
        className={control(touch, error)}
        {...props}
      >
        {children}
      </select>
      <Described id={`${id}-d`} error={error} helper={helper} />
    </div>
  );
}

export function TextAreaField({
  label,
  error,
  helper,
  className,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; error?: string; helper?: string }) {
  const id = useId();
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label htmlFor={id} className="text-label font-medium">
        {label}
      </label>
      <textarea
        id={id}
        rows={3}
        aria-invalid={error ? true : undefined}
        aria-describedby={error || helper ? `${id}-d` : undefined}
        className={cn(
          "w-full rounded-sm border bg-surface p-3 text-text",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
          error ? "border-danger" : "border-border-strong",
        )}
        {...props}
      />
      <Described id={`${id}-d`} error={error} helper={helper} />
    </div>
  );
}

export function CheckboxField({
  label,
  checked,
  onChange,
  disabled,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  const touch = useDensity() === "touch";
  return (
    <label className={cn("flex cursor-pointer items-center gap-3", touch ? "min-h-14" : "min-h-10")}>
      <input
        type="checkbox"
        className="size-5 accent-primary"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>{label}</span>
    </label>
  );
}

/** Number stepper with large − / + buttons for touch (party size, covers). */
export function Stepper({
  label,
  value,
  onChange,
  min = 1,
  max = 99,
  decrementLabel,
  incrementLabel,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  decrementLabel: string;
  incrementLabel: string;
}) {
  const id = useId();
  const touch = useDensity() === "touch";
  const size = touch ? "size-14" : "size-10";
  const set = (n: number) => onChange(Math.min(max, Math.max(min, Number.isFinite(n) ? n : min)));
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-label font-medium">
        {label}
      </label>
      <div className="flex items-center gap-2">
        <button
          type="button"
          aria-label={decrementLabel}
          disabled={value <= min}
          onClick={() => set(value - 1)}
          className={cn(
            size,
            "flex items-center justify-center rounded-sm border border-border-strong bg-surface hover:bg-surface-sunken disabled:opacity-50",
          )}
        >
          <MinusIcon aria-hidden weight="bold" className="size-5" />
        </button>
        <input
          id={id}
          type="number"
          inputMode="numeric"
          min={min}
          max={max}
          value={value}
          onChange={(e) => set(Number(e.target.value))}
          className={cn(
            "tabular w-20 rounded-sm border border-border-strong bg-surface text-center font-semibold",
            touch ? "h-14 text-h3" : "h-10 text-body",
          )}
        />
        <button
          type="button"
          aria-label={incrementLabel}
          disabled={value >= max}
          onClick={() => set(value + 1)}
          className={cn(
            size,
            "flex items-center justify-center rounded-sm border border-border-strong bg-surface hover:bg-surface-sunken disabled:opacity-50",
          )}
        >
          <PlusIcon aria-hidden weight="bold" className="size-5" />
        </button>
      </div>
    </div>
  );
}
