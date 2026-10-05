"use client";

import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { ChartFrame, ChartTooltip } from "@/components/charts/chart-frame";

export interface BandPoint {
  label: string;
  value: number;
  lower: number;
  upper: number;
}

/**
 * Design System 4.8: a forecast is a dashed line in the AI colour with its confidence band behind
 * it. There are no actuals for a day that has not happened, so no solid series is drawn.
 */
export function ForecastBandChart({
  data,
  valueLabel,
  rangeLabel,
  summary,
  caption,
  height = 260,
}: {
  data: readonly BandPoint[];
  valueLabel: string;
  rangeLabel: string;
  summary: string;
  caption: string;
  height?: number;
}) {
  const rows = data.map((d) => ({ ...d, band: [d.lower, d.upper] as [number, number] }));
  return (
    <ChartFrame
      height={height}
      summary={summary}
      caption={caption}
      columns={[caption, valueLabel, rangeLabel]}
      rows={data.map((d) => ({ label: d.label, values: [String(d.value), `${d.lower}-${d.upper}`] }))}
    >
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 640, height }}>
        <ComposedChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} accessibilityLayer={false}>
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
            width={36}
            allowDecimals={false}
            tick={{ fill: "var(--text-muted)", fontSize: 12 }}
          />
          <Tooltip
            cursor={{ stroke: "var(--border-strong)" }}
            content={({ active, payload, label }) =>
              active && payload?.length ? (
                <ChartTooltip
                  title={String(label)}
                  lines={[
                    { label: valueLabel, value: String(payload[0]?.payload.value), color: "var(--ai)" },
                    {
                      label: rangeLabel,
                      value: `${payload[0]?.payload.lower}-${payload[0]?.payload.upper}`,
                      color: "var(--ai-bg)",
                    },
                  ]}
                />
              ) : null
            }
          />
          <Area
            type="monotone"
            dataKey="band"
            stroke="none"
            fill="var(--ai)"
            fillOpacity={0.15}
            isAnimationActive={false}
            activeDot={false}
          />
          <Line
            type="monotone"
            dataKey="value"
            stroke="var(--ai)"
            strokeWidth={2.5}
            strokeDasharray="6 4"
            dot={{ r: 3, fill: "var(--ai)", stroke: "var(--surface)", strokeWidth: 1.5 }}
            activeDot={{ r: 5, fill: "var(--ai)", stroke: "var(--surface)", strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}
