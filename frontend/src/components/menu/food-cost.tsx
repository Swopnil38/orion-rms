"use client";

import { useTranslations } from "next-intl";

import { formatBpPercent } from "@/lib/backoffice/decimal";
import { cn } from "@/lib/cn";
import { useSurface } from "@/lib/surface";

/** Food cost above this share of price is flagged (a common restaurant target is 28–35%). */
export const FOOD_COST_WARN_BP = 3500;

/** Food cost % with a text + colour flag when it is above target (never colour alone). */
export function FoodCostText({ bp }: { bp: number | null }) {
  const t = useTranslations("menuAdmin");
  const { location } = useSurface();
  if (bp === null) return <span className="text-muted">—</span>;
  const high = bp > FOOD_COST_WARN_BP;
  return (
    <span className={cn("tabular", high && "font-semibold text-danger")}>
      {formatBpPercent(bp, location.locale || "en-US", 1)}
      {high ? <span className="ml-1 text-caption">({t("highCost")})</span> : null}
    </span>
  );
}
