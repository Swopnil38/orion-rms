"use client";

import { MinusIcon, PlusIcon } from "@phosphor-icons/react";

import { Button } from "@/components/ui/button";

/** Touch-size number stepper (covers, quantity, split ways). */
export function Stepper({
  label,
  value,
  onChange,
  min = 1,
  max = 99,
  decreaseLabel,
  increaseLabel,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  decreaseLabel: string;
  increaseLabel: string;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-col gap-1">
      <span className="text-label font-medium" aria-hidden>
        {label}
      </span>
      <div className="flex items-center gap-3">
        <Button
          size="lg"
          aria-label={decreaseLabel}
          disabled={value <= min}
          onClick={() => onChange(Math.max(min, value - 1))}
          icon={<MinusIcon aria-hidden weight="bold" className="size-5" />}
        />
        <output aria-live="polite" className="tabular min-w-12 text-center text-h2 font-semibold">
          {value}
        </output>
        <Button
          size="lg"
          aria-label={increaseLabel}
          disabled={value >= max}
          onClick={() => onChange(Math.min(max, value + 1))}
          icon={<PlusIcon aria-hidden weight="bold" className="size-5" />}
        />
      </div>
    </div>
  );
}

/** A row of single-choice chips (seat, course, tender, split mode). */
export function ChoiceChips<T extends string | number>({
  label,
  options,
  value,
  onChange,
  size = "md",
}: {
  label: string;
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  size?: "sm" | "md" | "lg";
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => (
        <Button
          key={String(o.value)}
          role="radio"
          aria-checked={o.value === value}
          size={size === "lg" ? "lg" : "md"}
          className="min-h-14 px-5"
          variant={o.value === value ? "primary" : "secondary"}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </Button>
      ))}
    </div>
  );
}
