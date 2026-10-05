"use client";

import { MagnifyingGlassIcon, PackageIcon, PlusIcon, WarningIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { StatStrip, StatTile } from "@/components/ui/stat-strip";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { INGREDIENT_CATEGORIES, useIngredients, useZones } from "@/lib/api/inventory";
import { formatQuantity, formatUnitCost, isDecimal, lineCostMinor, toScaled } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { formatMoney } from "@/lib/format";
import { cn } from "@/lib/cn";
import { useCan } from "@/lib/surface";

/** On hand as a whole percent of par (exact integer maths), capped at 100; null without a par level. */
const DEC = { maxFractionDigits: 12 };

function parPercent(onHand: string, par: string): number | null {
  if (!isDecimal(onHand, DEC) || !isDecimal(par, DEC)) return null;
  const parScaled = toScaled(par, 6);
  if (parScaled <= BigInt(0)) return null;
  const pct = Number((toScaled(onHand, 6) * BigInt(100)) / parScaled);
  return Math.min(100, pct);
}

/** INV-01 / INV-02: ingredients with on-hand (sum of the ledger), par, reorder point and cost. */
export function StockList({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const canEdit = useCan("inventory.edit");
  const { currency, locale } = useLocationMoney();
  const ingredients = useIngredients(locationId);
  const zones = useZones(locationId);
  const [query, setQuery] = useState("");
  const [zoneId, setZoneId] = useState("");
  const [category, setCategory] = useState("");
  const [lowOnly, setLowOnly] = useState(false);
  const zoneName = useMemo(() => new Map((zones.data ?? []).map((z) => [z.id ?? "", z.name])), [zones.data]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (ingredients.data ?? []).filter(
      (i) =>
        (!needle || i.name.toLowerCase().includes(needle)) &&
        (!zoneId || i.stock?.storage_zone_id === zoneId) &&
        (!category || i.category === category) &&
        (!lowOnly || i.below_reorder),
    );
  }, [ingredients.data, query, zoneId, category, lowOnly]);
  const lowCount = (ingredients.data ?? []).filter((i) => i.below_reorder).length;
  // Exact minor-unit arithmetic (no floats): on hand × average cost per base unit.
  const stockValue = (ingredients.data ?? []).reduce(
    (sum, i) =>
      i.stock && isDecimal(i.stock.on_hand, DEC) && isDecimal(i.stock.avg_unit_cost, DEC)
        ? sum + lineCostMinor(i.stock.on_hand, "1", i.stock.avg_unit_cost)
        : sum,
    0,
  );

  const action = canEdit ? (
    <Button asChild variant="primary">
      <Link href={`/m/${locationId}/inventory/ingredients/new`}>
        <PlusIcon aria-hidden className="size-5" />
        {t("newIngredient")}
      </Link>
    </Button>
  ) : null;

  return (
    <section>
      <SectionToolbar
        title={t("stockTitle")}
        description={lowCount ? t("lowStockSummary", { count: lowCount }) : t("stockHelp")}
        actions={action}
      />
      {ingredients.data && ingredients.data.length > 0 ? (
        <StatStrip label={t("statsLabel")}>
          <StatTile label={t("statIngredients")} value={ingredients.data.length} hint={t("statIngredientsHint")} />
          <StatTile
            label={t("statBelow")}
            value={lowCount}
            tone={lowCount ? "warning" : undefined}
            hint={lowCount ? t("statBelowHint") : t("statBelowNone")}
          />
          <StatTile
            label={t("statValue")}
            value={formatMoney({ amount: stockValue, currency }, locale)}
            hint={t("statValueHint")}
          />
          <StatTile label={t("statZones")} value={zones.data?.length ?? "—"} hint={t("statZonesHint")} />
        </StatStrip>
      ) : null}
      <Card className="mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4" role="search" aria-label={t("filters")}>
        <div className="relative">
          <Input
            label={t("search")}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="pl-9"
          />
          <MagnifyingGlassIcon aria-hidden className="absolute bottom-3 left-3 size-4 text-muted" />
        </div>
        <SelectField
          label={t("zone")}
          placeholder={t("allZones")}
          value={zoneId}
          onChange={(e) => setZoneId(e.target.value)}
          options={(zones.data ?? []).map((z) => ({ value: z.id ?? "", label: z.name }))}
        />
        <SelectField
          label={t("category")}
          placeholder={t("allCategories")}
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          options={INGREDIENT_CATEGORIES.map((c) => ({ value: c, label: t(`categories.${c}`) }))}
        />
        <div className="flex items-end">
          <CheckboxField
            label={t("belowReorderOnly")}
            checked={lowOnly}
            onChange={(e) => setLowOnly(e.target.checked)}
          />
        </div>
      </Card>
      {ingredients.isPending ? (
        <TableSkeleton />
      ) : ingredients.isError ? (
        <LoadError error={ingredients.error} onRetry={() => void ingredients.refetch()} />
      ) : ingredients.data.length === 0 ? (
        <EmptyState
          icon={<PackageIcon className="size-10" />}
          title={t("stockEmptyTitle")}
          body={t("stockEmptyBody")}
          action={action}
        />
      ) : visible.length === 0 ? (
        <p className="rounded-md border border-dashed border-border-strong p-6 text-center text-muted">
          {t("noMatches")}
        </p>
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th>{t("category")}</Th>
              <Th>{t("zone")}</Th>
              <Th numeric>{t("onHand")}</Th>
              <Th numeric>{t("par")}</Th>
              <Th numeric>{t("reorderPoint")}</Th>
              <Th numeric>{t("avgCost")}</Th>
              <Th>{t("status")}</Th>
            </Tr>
          </THead>
          <TBody>
            {visible.map((i) => {
              const unit = t(`units.${i.base_unit}`);
              return (
                <Tr key={i.id}>
                  <Td className="font-medium">
                    <Link
                      href={`/m/${locationId}/inventory/ingredients/${i.id}`}
                      className="underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                    >
                      {i.name}
                    </Link>
                    {i.is_prep ? (
                      <Badge tone="info" className="ml-2">
                        {t("prepBadge")}
                      </Badge>
                    ) : null}
                  </Td>
                  <Td className="text-muted">{t(`categories.${i.category}`)}</Td>
                  <Td className="text-muted">{zoneName.get(i.stock?.storage_zone_id ?? "") ?? "—"}</Td>
                  <Td numeric>
                    {i.stock ? (
                      <div className="flex flex-col items-end gap-1 py-1.5">
                        <span className="font-medium">
                          {t("qtyUnit", { qty: formatQuantity(i.stock.on_hand, locale), unit })}
                        </span>
                        <span aria-hidden className="block h-1 w-20 overflow-hidden rounded-full bg-surface-sunken">
                          <span
                            className={cn("block h-full rounded-full", i.below_reorder ? "bg-warning" : "bg-chart-1")}
                            style={{ width: `${parPercent(i.stock.on_hand, i.stock.par_level) ?? 0}%` }}
                          />
                        </span>
                      </div>
                    ) : (
                      "—"
                    )}
                  </Td>
                  <Td numeric>{i.stock ? formatQuantity(i.stock.par_level, locale) : "—"}</Td>
                  <Td numeric>{i.stock ? formatQuantity(i.stock.reorder_point, locale) : "—"}</Td>
                  <Td numeric>
                    {i.stock
                      ? t("perUnit", { cost: formatUnitCost(i.stock.avg_unit_cost, currency, locale), unit })
                      : "—"}
                  </Td>
                  <Td>
                    {i.below_reorder ? (
                      <Badge tone="warning" icon={<WarningIcon aria-hidden className="size-3" />}>
                        {t("belowReorder")}
                      </Badge>
                    ) : (
                      <Badge tone="success">{t("ok")}</Badge>
                    )}
                  </Td>
                </Tr>
              );
            })}
          </TBody>
        </Table>
      )}
    </section>
  );
}
