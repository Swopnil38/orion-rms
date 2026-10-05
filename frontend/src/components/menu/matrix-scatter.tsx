"use client";

import { useFormatter, useTranslations } from "next-intl";

import { ChartFrame } from "@/components/charts/chart-frame";
import type { MenuMatrix, Quadrant } from "@/lib/api/sage";
import { formatMoney } from "@/lib/format";
import { useSurface } from "@/lib/surface";

import { isQuadrant } from "./engineering-logic";

const W = 1040;
const H = 380;
const PAD = { left: 16, right: 16, top: 16, bottom: 16 };

const DOT: Record<Quadrant, string> = {
  star: "fill-success",
  plowhorse: "fill-warning",
  puzzle: "fill-info",
  dog: "fill-danger",
};
const TINT: Record<Quadrant, string> = {
  star: "fill-success-bg",
  plowhorse: "fill-warning-bg",
  puzzle: "fill-info-bg",
  dog: "fill-danger-bg",
};

/**
 * The matrix as a scatter plot: popularity (share of plates sold) across, margin per plate up, split
 * into the four quadrants at the thresholds the server used. Only plots rows the matrix API returned.
 */
export function MatrixScatter({ matrix }: { matrix: MenuMatrix }) {
  const t = useTranslations("menuEngineering");
  const format = useFormatter();
  const { location } = useSurface();
  const rows = matrix.rows.filter((r) => isQuadrant(r.quadrant));
  if (rows.length === 0) return null;

  const xThreshold = matrix.popularity_threshold_bp;
  const yThreshold = matrix.margin_threshold.amount;
  const xMax = Math.max(xThreshold * 1.6, ...rows.map((r) => r.mix_bp)) * 1.1 || 1;
  const yMin = Math.min(0, ...rows.map((r) => r.margin.amount));
  const yMax = Math.max(yThreshold * 1.4, ...rows.map((r) => r.margin.amount)) * 1.2 || 1;
  const sx = (v: number) => PAD.left + (v / xMax) * (W - PAD.left - PAD.right);
  const sy = (v: number) => H - PAD.bottom - ((v - yMin) / (yMax - yMin || 1)) * (H - PAD.top - PAD.bottom);
  const cx = sx(xThreshold);
  const cy = sy(yThreshold);
  const pct = (bp: number) => format.number(bp / 10_000, { style: "percent", maximumFractionDigits: 1 });
  const money = (amount: number) => formatMoney({ amount, currency: location.currency }, location.locale || "en-US");

  const corners: { q: Quadrant; x: number; y: number; w: number; h: number; anchor: "start" | "end" }[] = [
    { q: "puzzle", x: PAD.left, y: PAD.top, w: cx - PAD.left, h: cy - PAD.top, anchor: "start" },
    { q: "star", x: cx, y: PAD.top, w: W - PAD.right - cx, h: cy - PAD.top, anchor: "end" },
    { q: "dog", x: PAD.left, y: cy, w: cx - PAD.left, h: H - PAD.bottom - cy, anchor: "start" },
    { q: "plowhorse", x: cx, y: cy, w: W - PAD.right - cx, h: H - PAD.bottom - cy, anchor: "end" },
  ];

  return (
    <div className="flex flex-col gap-3">
      <ChartFrame
        height={H}
        summary={t("scatterSummary", { count: rows.length })}
        caption={t("scatterCaption")}
        columns={[t("item"), t("scatterQuadrant"), t("scatterPopularity"), t("margin")]}
        rows={rows.map((r) => ({
          label: r.name,
          values: [t(`quadrant.${r.quadrant as Quadrant}`), pct(r.mix_bp), money(r.margin.amount)],
        }))}
      >
        <svg viewBox={`0 0 ${W} ${H}`} className="size-full" aria-hidden>
          {corners.map((c) => (
            <g key={c.q}>
              <rect x={c.x} y={c.y} width={Math.max(0, c.w)} height={Math.max(0, c.h)} className={TINT[c.q]} />
              <text
                x={c.anchor === "start" ? c.x + 12 : c.x + c.w - 12}
                y={c.q === "puzzle" || c.q === "star" ? c.y + 22 : c.y + c.h - 12}
                textAnchor={c.anchor}
                className="fill-muted text-caption font-semibold uppercase"
              >
                {t(`quadrant.${c.q}`)}
              </text>
            </g>
          ))}
          <line
            x1={cx}
            x2={cx}
            y1={PAD.top}
            y2={H - PAD.bottom}
            className="stroke-border-strong"
            strokeDasharray="4 4"
          />
          <line
            x1={PAD.left}
            x2={W - PAD.right}
            y1={cy}
            y2={cy}
            className="stroke-border-strong"
            strokeDasharray="4 4"
          />
          {rows.map((r) => {
            const x = sx(r.mix_bp);
            const y = sy(r.margin.amount);
            const left = x > W * 0.8;
            return (
              <g key={r.item_id}>
                <circle cx={x} cy={y} r={7} className={`${DOT[r.quadrant as Quadrant]} stroke-surface`} strokeWidth={2}>
                  <title>{`${r.name}: ${pct(r.mix_bp)}, ${money(r.margin.amount)}`}</title>
                </circle>
                <text
                  x={left ? x - 12 : x + 12}
                  y={y + 4}
                  textAnchor={left ? "end" : "start"}
                  className="fill-text text-caption font-medium"
                >
                  {r.name}
                </text>
              </g>
            );
          })}
        </svg>
      </ChartFrame>
    </div>
  );
}
