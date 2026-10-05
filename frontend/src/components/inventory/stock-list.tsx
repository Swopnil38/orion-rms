"use client";

import { MagnifyingGlassIcon, PackageIcon, PlusIcon, WarningIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { INGREDIENT_CATEGORIES, useIngredients, useZones } from "@/lib/api/inventory";
import { formatQuantity, formatUnitCost } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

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
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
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
      </div>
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
                    {i.stock ? t("qtyUnit", { qty: formatQuantity(i.stock.on_hand, locale), unit }) : "—"}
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
