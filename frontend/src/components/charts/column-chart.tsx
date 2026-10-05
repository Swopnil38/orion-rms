"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { ChartFrame, ChartTooltip } from "./chart-frame";

export interface ColumnPoint {
  label: string;
  value: number;
}

/** Columns for one value per bucket (hours of the day); the peak is drawn in the accent colour. */
export function ColumnChart({
  data,
  format,
  formatAxis,
  valueLabel,
  summary,
  caption,
  height = 220,
}: {
  data: readonly ColumnPoint[];
  format: (v: number) => string;
  /** Shorter figure for the value axis; defaults to `format`. */
  formatAxis?: (v: number) => string;
  valueLabel: string;
  summary: string;
  caption: string;
  height?: number;
}) {
  const peak = Math.max(0, ...data.map((d) => d.value));
  return (
    <ChartFrame
      height={height}
      summary={summary}
      caption={caption}
      columns={[caption, valueLabel]}
      rows={data.map((d) => ({ label: d.label, values: [format(d.value)] }))}
    >
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 640, height }}>
        <BarChart
          data={data.map((d) => ({ ...d }))}
          margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
          accessibilityLayer={false}
        >
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" strokeOpacity={0.7} />
          <XAxis
            dataKey="label"
            tickLine={false}
            axisLine={false}
            tick={{ fill: "var(--text-muted)", fontSize: 12 }}
            interval="preserveStartEnd"
            minTickGap={16}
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
                    { label: valueLabel, value: format(Number(payload[0]?.value ?? 0)), color: "var(--chart-1)" },
                  ]}
                />
              ) : null
            }
          />
          <Bar dataKey="value" radius={[6, 6, 0, 0]} maxBarSize={28} isAnimationActive={false}>
            {data.map((d) => (
              <Cell key={d.label} fill={peak > 0 && d.value === peak ? "var(--chart-2)" : "var(--chart-1)"} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}
