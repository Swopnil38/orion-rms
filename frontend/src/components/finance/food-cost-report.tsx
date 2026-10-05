"use client";

import { DownloadSimpleIcon, ForkKnifeIcon, TrendDownIcon, TrendUpIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { QueryState } from "@/components/staff/query-state";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { formatQuantity } from "@/lib/backoffice/decimal";
import { ApiError } from "@/lib/api/client";
import { useFinanceDownload, useFoodCost, type FoodCost } from "@/lib/api/finance";
import { useIngredients } from "@/lib/api/inventory";
import { useCan, useSurface } from "@/lib/surface";

import { groupByCategory } from "./food-cost-math";
import { periodError, presetPeriod, varianceTone, type Period } from "./period";
import { PeriodPicker } from "./period-picker";

type View = "ingredient" | "category";

/** Theoretical vs actual food cost, by ingredient or category, with CSV (FIN-04). */
export function FoodCostReport() {
  const t = useTranslations("financeFoodCost");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const [period, setPeriod] = useState<Period>(() => presetPeriod("month", today));
  const [view, setView] = useState<View>("ingredient");
  const invalid = periodError(period) !== null;
  const query = useFoodCost(location.id, invalid ? presetPeriod("month", today) : period);
  const download = useFinanceDownload(location.id);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PeriodPicker period={period} onChange={setPeriod} today={today} />
        <Button
          variant="secondary"
          disabled={invalid}
          loading={download.isPending}
          icon={<DownloadSimpleIcon aria-hidden className="size-4" />}
          onClick={() =>
            download.mutate(
              { kind: "food-cost", period },
              {
                onError: (e) =>
                  toast({
                    tone: "error",
                    title: t("downloadFailed"),
                    description: e instanceof ApiError ? e.message : tc("errorGeneric"),
                  }),
              },
            )
          }
        >
          {t("downloadCsv")}
        </Button>
      </div>
      {invalid ? null : (
        <QueryState query={query} rows={6}>
          {(report) => <Report report={report} view={view} onView={setView} />}
        </QueryState>
      )}
    </div>
  );
}

function Stat({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <Card className="flex flex-col gap-1 p-4">
      <span className="text-label text-muted">{label}</span>
      <span className="text-h2 font-bold">{children}</span>
      {hint ? <span className="text-caption text-muted">{hint}</span> : null}
    </Card>
  );
}

function VarianceBadge({ bp, label }: { bp: number | null; label: string }) {
  const fmt = useLocationFormat();
  const tone = varianceTone(bp);
  if (bp == null) return <span className="text-muted">—</span>;
  const icon =
    tone === "danger" || tone === "warning" ? (
      <TrendUpIcon aria-hidden weight="bold" className="size-3.5" />
    ) : tone === "success" ? (
      <TrendDownIcon aria-hidden weight="bold" className="size-3.5" />
    ) : undefined;
  return (
    <Badge tone={tone} icon={icon} aria-label={label}>
      {bp > 0 ? "+" : ""}
      {fmt.percentBp(bp)}
    </Badge>
  );
}

function Report({ report, view, onView }: { report: FoodCost; view: View; onView: (view: View) => void }) {
  const t = useTranslations("financeFoodCost");
  const ti = useTranslations("inventoryAdmin");
  const fmt = useLocationFormat();
  const canSeeInventory = useCan("inventory.view");
  const { location } = useSurface();
  const ingredients = useIngredients(location.id, { enabled: canSeeInventory });
  const categories = useMemo(
    () => new Map((ingredients.data ?? []).map((i) => [i.id, i.category as string])),
    [ingredients.data],
  );
  const byCategory = useMemo(
    () => groupByCategory(report.lines, (id) => categories.get(id)),
    [report.lines, categories],
  );
  const lines = useMemo(
    () => [...report.lines].sort((a, b) => b.variance_cost.amount - a.variance_cost.amount),
    [report.lines],
  );

  return (
    <>
      <section aria-label={t("summary")} className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label={t("netSales")} hint={t("range", { start: fmt.date(report.start), end: fmt.date(report.end) })}>
          <MoneyText value={report.net_sales} />
        </Stat>
        <Stat label={t("theoretical")} hint={t("theoreticalHint")}>
          <MoneyText value={report.theoretical_cost} />
          <span className="ml-2 text-body font-medium text-muted">{fmt.percentBp(report.theoretical_percent_bp)}</span>
        </Stat>
        <Stat label={t("actual")} hint={t("actualHint")}>
          <MoneyText value={report.actual_cost} />
          <span className="ml-2 text-body font-medium text-muted">{fmt.percentBp(report.actual_percent_bp)}</span>
        </Stat>
        <Stat label={t("variance")} hint={t("varianceHint")}>
          <MoneyText value={report.variance_cost} />
          <span className="ml-2">
            <VarianceBadge bp={report.variance_percent_bp} label={t("varianceOfSales")} />
          </span>
        </Stat>
      </section>

      {report.lines.length === 0 ? (
        <EmptyState icon={<ForkKnifeIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <section className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-h3 font-semibold">{view === "ingredient" ? t("byIngredient") : t("byCategory")}</h2>
            <div role="group" aria-label={t("viewLabel")} className="flex gap-2">
              {(["ingredient", "category"] as const).map((v) => (
                <Button
                  key={v}
                  size="sm"
                  variant={view === v ? "primary" : "secondary"}
                  aria-pressed={view === v}
                  onClick={() => onView(v)}
                >
                  {v === "ingredient" ? t("viewIngredient") : t("viewCategory")}
                </Button>
              ))}
            </div>
          </div>
          {view === "ingredient" ? (
            <Table>
              <caption className="sr-only">{t("byIngredient")}</caption>
              <THead>
                <Tr>
                  <Th>{t("ingredient")}</Th>
                  <Th numeric>{t("theoreticalQty")}</Th>
                  <Th numeric>{t("actualQty")}</Th>
                  <Th numeric>{t("varianceQty")}</Th>
                  <Th numeric>{t("theoreticalCost")}</Th>
                  <Th numeric>{t("actualCost")}</Th>
                  <Th numeric>{t("varianceCost")}</Th>
                  <Th numeric className="hidden lg:table-cell">
                    {t("waste")}
                  </Th>
                </Tr>
              </THead>
              <TBody>
                {lines.map((l) => {
                  const unit = ti(`units.${l.base_unit as "g" | "ml" | "each"}`);
                  const qty = (v: string) => `${formatQuantity(v, fmt.locale)} ${unit}`;
                  return (
                    <Tr key={l.ingredient_id}>
                      <Td className="font-medium">{l.ingredient_name}</Td>
                      <Td numeric>{qty(l.theoretical_quantity)}</Td>
                      <Td numeric>{qty(l.actual_quantity)}</Td>
                      <Td numeric>{qty(l.variance_quantity)}</Td>
                      <Td numeric>
                        <MoneyText value={l.theoretical_cost} />
                      </Td>
                      <Td numeric>
                        <MoneyText value={l.actual_cost} />
                      </Td>
                      <Td numeric className={l.variance_cost.amount > 0 ? "text-danger" : undefined}>
                        <MoneyText value={l.variance_cost} />
                      </Td>
                      <Td numeric className="hidden lg:table-cell">
                        <MoneyText value={l.waste_cost} />
                      </Td>
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
          ) : (
            <Table>
              <caption className="sr-only">{t("byCategory")}</caption>
              <THead>
                <Tr>
                  <Th>{t("category")}</Th>
                  <Th numeric>{t("ingredients")}</Th>
                  <Th numeric>{t("theoreticalCost")}</Th>
                  <Th numeric>{t("actualCost")}</Th>
                  <Th numeric>{t("varianceCost")}</Th>
                  <Th numeric className="hidden lg:table-cell">
                    {t("waste")}
                  </Th>
                </Tr>
              </THead>
              <TBody>
                {byCategory.map((row) => {
                  const money = (amount: number) => ({ amount, currency: report.net_sales.currency });
                  return (
                    <Tr key={row.category}>
                      <Td className="font-medium">{ti(`categories.${row.category as "produce"}`)}</Td>
                      <Td numeric>{row.ingredients}</Td>
                      <Td numeric>
                        <MoneyText value={money(row.theoretical)} />
                      </Td>
                      <Td numeric>
                        <MoneyText value={money(row.actual)} />
                      </Td>
                      <Td numeric className={row.variance > 0 ? "text-danger" : undefined}>
                        <MoneyText value={money(row.variance)} />
                      </Td>
                      <Td numeric className="hidden lg:table-cell">
                        <MoneyText value={money(row.waste)} />
                      </Td>
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
          )}
          {view === "category" && !canSeeInventory ? (
            <p className="text-caption text-muted">{t("noCategories")}</p>
          ) : null}
        </section>
      )}
    </>
  );
}
