import type { ReactNode } from "react";

/** Ranked horizontal bars (top items, sales by category). Values are already formatted by the caller. */
export function BarList({
  rows,
  label,
}: {
  rows: readonly { key: string; name: ReactNode; amount: number; display: ReactNode; detail?: ReactNode }[];
  label: string;
}) {
  const max = Math.max(0, ...rows.map((r) => r.amount));
  return (
    <ul aria-label={label} className="flex flex-col gap-4">
      {rows.map((row, index) => (
        <li key={row.key} className="flex flex-col gap-1.5">
          <div className="flex items-baseline justify-between gap-3 text-body">
            <span className="flex min-w-0 items-baseline gap-2 font-medium">
              <span className="tabular w-5 shrink-0 text-caption text-subtle">{index + 1}</span>
              <span className="truncate">{row.name}</span>
            </span>
            <span className="tabular shrink-0 font-semibold">{row.display}</span>
          </div>
          <div className="flex items-center gap-3 pl-7">
            <span aria-hidden className="h-2 flex-1 overflow-hidden rounded-full bg-surface-sunken">
              <span
                className="block h-full rounded-full bg-chart-1"
                style={{ width: `${max > 0 ? Math.max(4, (row.amount / max) * 100) : 0}%` }}
              />
            </span>
            {row.detail ? <span className="tabular shrink-0 text-caption text-muted">{row.detail}</span> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}
