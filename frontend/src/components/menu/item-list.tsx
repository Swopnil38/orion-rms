"use client";

import { BookOpenTextIcon, MagnifyingGlassIcon, PlusIcon, ProhibitIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { StatStrip, StatTile } from "@/components/ui/stat-strip";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { usePlateCosts } from "@/lib/api/inventory";
import { useCategories, useMenuItems, useMenus, useSetEightySix, type MenuItem } from "@/lib/api/menu";
import { foodCostBp } from "@/lib/backoffice/decimal";
import { useCan, useMinor } from "@/lib/surface";

import { FoodCostText } from "./food-cost";

/** MNU-02 / MNU-04 / MNU-05: every item with price, plate cost, food cost % and 86 state. */
export function ItemList({ locationId }: { locationId: string }) {
  const t = useTranslations("menuAdmin");
  const canEdit = useCan("menu.edit");
  const canEightySix = useCan("menu.eighty_six");
  const canCost = useCan("inventory.edit");
  const minor = useMinor();
  const items = useMenuItems(locationId);
  const categories = useCategories(locationId);
  const menus = useMenus(locationId);
  const plateCosts = usePlateCosts(locationId, { enabled: canCost });
  const setEightySix = useSetEightySix(locationId);
  const [menuId, setMenuId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [query, setQuery] = useState("");

  const categoryById = useMemo(() => new Map((categories.data ?? []).map((c) => [c.id, c])), [categories.data]);
  const costByItem = useMemo(
    () => new Map((plateCosts.data ?? []).map((p) => [p.item_id, p.plate_cost.amount])),
    [plateCosts.data],
  );

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (items.data ?? []).filter((item) => {
      const category = categoryById.get(item.category_id);
      if (menuId && category?.menu_id !== menuId) return false;
      if (categoryId && item.category_id !== categoryId) return false;
      return !needle || item.name.toLowerCase().includes(needle);
    });
  }, [items.data, categoryById, menuId, categoryId, query]);

  const toggle86 = (item: MenuItem) =>
    setEightySix.mutate(
      { itemId: item.id, is86d: !item.is_86d },
      {
        onSuccess: (updated) =>
          toast({
            tone: "success",
            title: updated.is_86d ? t("eightySixed", { name: updated.name }) : t("backOn", { name: updated.name }),
          }),
        onError: (error) => toast({ tone: "error", title: error.message }),
      },
    );

  const newItem = canEdit ? (
    <Button asChild variant="primary">
      <Link href={`/m/${locationId}/menu/items/new`}>
        <PlusIcon aria-hidden className="size-5" />
        {t("newItem")}
      </Link>
    </Button>
  ) : null;

  const categoryOptions = (categories.data ?? [])
    .filter((c) => !menuId || c.menu_id === menuId)
    .map((c) => ({ value: c.id, label: c.name }));

  return (
    <section aria-labelledby="menu-items-heading">
      <SectionToolbar title={<span id="menu-items-heading">{t("itemsTitle")}</span>} actions={newItem} />
      {items.data && items.data.length > 0 ? (
        <StatStrip label={t("statsLabel")}>
          <StatTile label={t("statItems")} value={items.data.length} />
          <StatTile
            label={t("statActive")}
            value={items.data.filter((i) => i.is_active).length}
            hint={t("statActiveHint", { count: items.data.filter((i) => !i.is_active).length })}
          />
          <StatTile
            label={t("stat86")}
            value={items.data.filter((i) => i.is_86d).length}
            tone={items.data.some((i) => i.is_86d) ? "danger" : undefined}
            hint={t("stat86Hint")}
          />
          {canCost && plateCosts.data ? (
            <StatTile
              label={t("statNoRecipe")}
              value={items.data.filter((i) => !costByItem.has(i.id)).length}
              hint={t("statNoRecipeHint")}
            />
          ) : null}
        </StatStrip>
      ) : null}
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <SelectField
          label={t("filterMenu")}
          placeholder={t("allMenus")}
          value={menuId}
          onChange={(e) => {
            setMenuId(e.target.value);
            setCategoryId("");
          }}
          options={(menus.data ?? []).map((m) => ({ value: m.id, label: m.name }))}
        />
        <SelectField
          label={t("filterCategory")}
          placeholder={t("allCategories")}
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
          options={categoryOptions}
        />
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
      </div>

      {items.isPending || categories.isPending ? (
        <TableSkeleton />
      ) : items.isError ? (
        <LoadError error={items.error} onRetry={() => void items.refetch()} />
      ) : items.data.length === 0 ? (
        <EmptyState
          icon={<BookOpenTextIcon className="size-10" />}
          title={t("itemsEmptyTitle")}
          body={t("itemsEmptyBody")}
          action={newItem}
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
              <Th numeric>{t("price")}</Th>
              {canCost ? <Th numeric>{t("plateCost")}</Th> : null}
              {canCost ? <Th numeric>{t("foodCost")}</Th> : null}
              <Th>{t("status")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {visible.map((item) => {
              const plate = costByItem.get(item.id);
              return (
                <Tr key={item.id}>
                  <Td className="font-medium">
                    <Link
                      href={`/m/${locationId}/menu/items/${item.id}`}
                      className="underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                    >
                      {item.name}
                    </Link>
                  </Td>
                  <Td className="text-muted">{categoryById.get(item.category_id)?.name ?? "—"}</Td>
                  <Td numeric>
                    <span className="inline-flex items-center gap-2">
                      {item.price_override ? <Badge tone="info">{t("overrideBadge")}</Badge> : null}
                      <MoneyText value={item.effective_price} />
                    </span>
                  </Td>
                  {canCost ? (
                    <Td numeric>
                      {plate === undefined ? (
                        <span className="text-muted">{t("noRecipe")}</span>
                      ) : (
                        <MoneyText value={minor(plate)} />
                      )}
                    </Td>
                  ) : null}
                  {canCost ? (
                    <Td numeric>
                      <FoodCostText bp={plate === undefined ? null : foodCostBp(plate, item.effective_price.amount)} />
                    </Td>
                  ) : null}
                  <Td>
                    <span className="flex flex-wrap gap-1">
                      {item.is_86d ? (
                        <Badge tone="danger" icon={<ProhibitIcon aria-hidden className="size-3" />}>
                          {t("eightySixBadge")}
                        </Badge>
                      ) : null}
                      {item.is_active ? (
                        <Badge tone="success">{t("active")}</Badge>
                      ) : (
                        <Badge tone="neutral">{t("inactive")}</Badge>
                      )}
                    </span>
                  </Td>
                  <Td className="text-right">
                    {canEightySix ? (
                      <Button
                        size="sm"
                        variant={item.is_86d ? "secondary" : "ghost"}
                        loading={setEightySix.isPending && setEightySix.variables?.itemId === item.id}
                        onClick={() => toggle86(item)}
                        aria-label={
                          item.is_86d ? t("backOnLabel", { name: item.name }) : t("eightySixLabel", { name: item.name })
                        }
                      >
                        {item.is_86d ? t("backOnAction") : t("eightySixAction")}
                      </Button>
                    ) : null}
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
