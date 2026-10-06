"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { ChartFrame, ChartTooltip } from "./chart-frame";

export interface PairedPoint {
  label: string;
  a: number;
  b: number;
}

/**
 * Two columns per bucket (revenue next to expenses by month). The first series is `--chart-1`,
 * the second `--chart-2`; a legend names both because colour alone must not carry the meaning.
 */
export function PairedColumnChart({
  data,
  format,
  formatAxis,
  labelA,
  labelB,
  summary,
  caption,
  height = 240,
}: {
  data: readonly PairedPoint[];
  format: (v: number) => string;
  formatAxis?: (v: number) => string;
  labelA: string;
  labelB: string;
  summary: string;
  caption: string;
  height?: number;
}) {
  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-wrap gap-4 text-label text-muted">
        {[
          { label: labelA, color: "var(--chart-1)" },
          { label: labelB, color: "var(--chart-2)" },
        ].map((s) => (
          <li key={s.label} className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-full" style={{ background: s.color }} />
            {s.label}
          </li>
        ))}
      </ul>
      <ChartFrame
        height={height}
        summary={summary}
        caption={caption}
        columns={[caption, labelA, labelB]}
        rows={data.map((d) => ({ label: d.label, values: [format(d.a), format(d.b)] }))}
      >
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 640, height }}>
          <BarChart
            data={data.map((d) => ({ ...d }))}
            margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
            barGap={4}
            accessibilityLayer={false}
          >
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" strokeOpacity={0.7} />
            <XAxis
              dataKey="label"
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--text-muted)", fontSize: 12 }}
            />
            <YAxis
              tickLine={false}
              axisLine={false}
              width={56}
              tick={{ fill: "var(--text-muted)", fontSize: 12 }}
              tickFormatter={(v: number) => (formatAxis ?? format)(v)}
            />
            <Tooltip
              cursor={{ fill: "var(--surface-sunken)", opacity: 0.6 }}
              content={({ active, payload, label }) =>
                active && payload?.length ? (
                  <ChartTooltip
                    title={String(label)}
                    lines={[
                      { label: labelA, value: format(Number(payload[0]?.payload.a ?? 0)), color: "var(--chart-1)" },
                      { label: labelB, value: format(Number(payload[0]?.payload.b ?? 0)), color: "var(--chart-2)" },
                    ]}
                  />
                ) : null
              }
            />
            <Bar dataKey="a" fill="var(--chart-1)" radius={[6, 6, 0, 0]} maxBarSize={24} isAnimationActive={false} />
            <Bar dataKey="b" fill="var(--chart-2)" radius={[6, 6, 0, 0]} maxBarSize={24} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </ChartFrame>
    </div>
  );
}
