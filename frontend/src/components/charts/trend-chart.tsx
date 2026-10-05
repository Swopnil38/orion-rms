"use client";

import { useId } from "react";
import { Area, AreaChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { ChartFrame, ChartTooltip } from "./chart-frame";

export interface TrendPoint {
  /** Short axis label, for example "Mon 5". */
  label: string;
  value: number;
  /** Optional comparison series (same period last week), drawn dashed. */
  compare?: number;
}

/**
 * Daily trend: filled area for the series, optional dashed comparison line (Design System §4.9).
 * Values are plain numbers in the unit the caller formats (money callers pass minor units).
 */
export function TrendChart({
  data,
  format,
  formatAxis,
  valueLabel,
  compareLabel,
  summary,
  caption,
  height = 240,
}: {
  data: readonly TrendPoint[];
  format: (v: number) => string;
  /** Shorter figure for the value axis; defaults to `format`. */
  formatAxis?: (v: number) => string;
  valueLabel: string;
  compareLabel?: string;
  summary: string;
  caption: string;
  height?: number;
}) {
  const id = useId().replace(/:/g, "");
  const hasCompare = data.some((d) => d.compare !== undefined);
  return (
    <ChartFrame
      height={height}
      summary={summary}
      caption={caption}
      columns={hasCompare && compareLabel ? [caption, valueLabel, compareLabel] : [caption, valueLabel]}
      rows={data.map((d) => ({
        label: d.label,
        values: hasCompare ? [format(d.value), d.compare === undefined ? "" : format(d.compare)] : [format(d.value)],
      }))}
    >
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 640, height }}>
        <AreaChart
          data={data.map((d) => ({ ...d }))}
          margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
          accessibilityLayer={false}
        >
          <defs>
            <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.3} />
              <stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" strokeOpacity={0.7} />
          <XAxis
            dataKey="label"
            tickLine={false}
            axisLine={false}
            tick={{ fill: "var(--text-muted)", fontSize: 12 }}
            interval="preserveStartEnd"
            minTickGap={24}
          />
          <YAxis
            tickLine={false}
            axisLine={false}
            width={56}
            tick={{ fill: "var(--text-muted)", fontSize: 12 }}
            tickFormatter={(v: number) => (formatAxis ?? format)(v)}
          />
          <Tooltip
            cursor={{ stroke: "var(--border-strong)" }}
            content={({ active, payload, label }) =>
              active && payload?.length ? (
                <ChartTooltip
                  title={String(label)}
                  lines={[
                    {
                      label: valueLabel,
                      value: format(Number(payload[0]?.payload.value ?? 0)),
                      color: "var(--chart-1)",
                    },
                    ...(payload[0]?.payload.compare !== undefined && compareLabel
                      ? [
                          {
                            label: compareLabel,
                            value: format(Number(payload[0].payload.compare)),
                            color: "var(--chart-7)",
                          },
                        ]
                      : []),
                  ]}
                />
              ) : null
            }
          />
          <Area
            type="monotone"
            dataKey="value"
            stroke="var(--chart-1)"
            strokeWidth={2.5}
            fill={`url(#${id})`}
            dot={false}
            activeDot={{ r: 4, fill: "var(--chart-1)", stroke: "var(--surface)", strokeWidth: 2 }}
            isAnimationActive={false}
          />
          {hasCompare ? (
            <Line
              type="monotone"
              dataKey="compare"
              stroke="var(--chart-7)"
              strokeWidth={2}
              strokeDasharray="5 4"
              dot={false}
              isAnimationActive={false}
            />
          ) : null}
        </AreaChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}
