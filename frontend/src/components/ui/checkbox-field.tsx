"use client";

import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";

import { cn } from "@/lib/cn";

export interface CheckboxFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: ReactNode;
  description?: ReactNode;
}

/** A checkbox with its label as one 40 px target (Design System §4.2). */
export const CheckboxField = forwardRef<HTMLInputElement, CheckboxFieldProps>(function CheckboxField(
  { label, description, className, ...props },
  ref,
) {
  return (
    <label
      className={cn(
        "flex min-h-10 cursor-pointer items-center gap-3 rounded-sm px-2 hover:bg-surface-sunken",
        "has-disabled:cursor-not-allowed has-disabled:opacity-50",
        className,
      )}
    >
      <input ref={ref} type="checkbox" className="size-4 shrink-0 accent-primary" {...props} />
      <span className="flex flex-col">
        <span className="text-body">{label}</span>
        {description ? <span className="text-caption text-muted">{description}</span> : null}
      </span>
    </label>
  );
});

/** A labelled group of checkboxes for multi-select sets (allergens, dietary tags, routes). */
export function CheckboxGroup<T extends string>({
  legend,
  options,
  value,
  onChange,
  columns = 2,
  disabled,
}: {
  legend: string;
  options: readonly { value: T; label: string }[];
  value: readonly T[];
  onChange: (next: T[]) => void;
  columns?: 1 | 2 | 3;
  disabled?: boolean;
}) {
  const toggle = (option: T, checked: boolean) =>
    onChange(checked ? [...value, option] : value.filter((v) => v !== option));
  return (
    <fieldset className="flex flex-col gap-1" disabled={disabled}>
      <legend className="mb-1 text-label font-medium text-text">{legend}</legend>
      <div
        className={cn(
          "grid gap-x-4",
          columns === 1 ? "grid-cols-1" : columns === 2 ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-2 sm:grid-cols-3",
        )}
      >
        {options.map((option) => (
          <CheckboxField
            key={option.value}
            label={option.label}
            checked={value.includes(option.value)}
            onChange={(e) => toggle(option.value, e.target.checked)}
          />
        ))}
      </div>
    </fieldset>
  );
}
