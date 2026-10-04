"use client";

import { cn } from "@/lib/cn";
import type { Money } from "@/lib/format";
import { useMoney } from "@/lib/surface";

/** Money in the location's locale, tabular figures so columns line up. */
export function MoneyText({ value, className }: { value: Money | null | undefined; className?: string }) {
  const format = useMoney();
  return <span className={cn("tabular", className)}>{format(value)}</span>;
}
