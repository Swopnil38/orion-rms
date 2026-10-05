import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

/** A headline number: small label, big tabular value, optional one-line hint (house style rule 1). */
export function StatTile({
  label,
  value,
  hint,
  tone,
}: {
  label: ReactNode;
  value: ReactNode;
  hint?: ReactNode;
  /** Colours the value for a state that needs attention; the hint must say why in words too. */
  tone?: "warning" | "danger" | "success";
}) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-border bg-surface p-5 shadow-1">
      <dt className="text-label font-medium text-muted">{label}</dt>
      <dd
        className={cn(
          "tabular text-h1 font-bold tracking-tight",
          tone === "warning" && "text-warning",
          tone === "danger" && "text-danger",
          tone === "success" && "text-success",
        )}
      >
        {value}
      </dd>
      {hint ? <dd className="text-caption text-muted">{hint}</dd> : null}
    </div>
  );
}

/** A row of 3 to 5 StatTiles. Wrap tiles as direct children. */
export function StatStrip({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <dl aria-label={label} className={cn("mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4", className)}>
      {children}
    </dl>
  );
}
