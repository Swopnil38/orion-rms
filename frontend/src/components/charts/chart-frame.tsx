import type { ReactNode } from "react";

export interface ChartRow {
  label: string;
  values: readonly string[];
}

/**
 * Picture plus its text alternative (Design System §4.9, §5): the chart is exposed as one image with
 * a summary, and the same figures are available to assistive tech as a table.
 */
export function ChartFrame({
  summary,
  caption,
  columns,
  rows,
  children,
  height,
}: {
  summary: string;
  caption: string;
  columns: readonly string[];
  rows: readonly ChartRow[];
  children: ReactNode;
  height: number;
}) {
  return (
    <figure style={{ height }} className="relative w-full">
      <div role="img" aria-label={summary} className="size-full">
        {children}
      </div>
      <table className="sr-only">
        <caption>{caption}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row">{row.label}</th>
              {row.values.map((v, i) => (
                <td key={i}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

/** Tooltip card: `--surface-raised` with `--shadow-2` (Design System §4.9). */
export function ChartTooltip({
  title,
  lines,
}: {
  title: string;
  lines: { label: string; value: string; color: string }[];
}) {
  return (
    <div className="rounded-sm border border-border bg-surface-raised px-3 py-2 text-label text-text shadow-2">
      <p className="mb-1 font-semibold">{title}</p>
      <ul className="flex flex-col gap-0.5">
        {lines.map((l) => (
          <li key={l.label} className="flex items-center gap-2">
            <span aria-hidden className="size-2 rounded-full" style={{ background: l.color }} />
            <span className="text-muted">{l.label}</span>
            <span className="tabular ml-auto font-medium">{l.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
