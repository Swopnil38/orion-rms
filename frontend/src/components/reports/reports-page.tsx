"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";

import { SectionTabs } from "@/components/staff/section-tabs";
import { useBusinessDay } from "@/components/staff/use-location-format";
import { FoodCostReport } from "@/components/finance/food-cost-report";
import { PnlReport } from "@/components/finance/pnl-report";
import { PageHeader } from "@/components/ui/page-header";
import { useCan } from "@/lib/surface";

import { EndOfDayReport } from "./end-of-day";
import { ShiftReportLookup } from "./shift-report";
import { TipPoolView } from "./tip-pool";

const TABS = ["eod", "tips", "shift", "foodCost", "pnl"] as const;
type Tab = (typeof TABS)[number];

/** Reports (FIN-01, FIN-03, STF-06 tips, J-04 shift reports). Tab and day live in the URL. */
export function ReportsPage() {
  const t = useTranslations("reportsCommon");
  const tf = useTranslations("financeCommon");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { today, thisWeek } = useBusinessDay();
  const canFoodCost = useCan("reports.food_cost");
  const canPnl = useCan("finance.view");
  const raw = params.get("tab");
  const allowed = (key: Tab) => (key === "foodCost" ? canFoodCost : key === "pnl" ? canPnl : true);
  const tab: Tab = TABS.includes(raw as Tab) && allowed(raw as Tab) ? (raw as Tab) : "eod";
  const day = params.get("day") ?? today;
  const set = (next: Record<string, string>) => {
    const query = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) query.set(k, v);
    router.replace(`${pathname}?${query.toString()}`, { scroll: false });
  };
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <SectionTabs
        label={t("tabs")}
        active={tab}
        onChange={(key) => set({ tab: key })}
        tabs={[
          { key: "eod", label: t("tabEod") },
          { key: "tips", label: t("tabTips") },
          { key: "shift", label: t("tabShift") },
          ...(canFoodCost ? [{ key: "foodCost" as const, label: tf("tabFoodCost") }] : []),
          ...(canPnl ? [{ key: "pnl" as const, label: tf("tabPnl") }] : []),
        ]}
      >
        {tab === "eod" ? (
          <EndOfDayReport day={day} today={today} onDayChange={(d) => set({ day: d })} />
        ) : tab === "tips" ? (
          <TipPoolView thisWeek={thisWeek} />
        ) : tab === "foodCost" ? (
          <FoodCostReport />
        ) : tab === "pnl" ? (
          <PnlReport />
        ) : (
          <ShiftReportLookup today={today} />
        )}
      </SectionTabs>
    </>
  );
}
