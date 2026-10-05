"use client";

import { ForkKnifeIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxGroup } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import type { MenuItem, PublicMenu } from "@/lib/api/public";
import { ALLERGEN_KEYS, DIETARY_KEYS } from "@/lib/public/cart";

import { useFormatMinor } from "./public-page";

export interface MenuFilters {
  allergens: string[];
  dietary: string[];
}

/** Allergens to avoid and dietary needs, applied by the server so a hidden dish can never be ordered. */
export function MenuFilterPanel({ value, onChange }: { value: MenuFilters; onChange: (next: MenuFilters) => void }) {
  const t = useTranslations("guestTable.filters");
  const td = useTranslations("diet");
  const active = value.allergens.length + value.dietary.length;
  return (
    <details className="rounded-md border border-border bg-surface p-4" open={active > 0 ? true : undefined}>
      <summary className="flex min-h-11 cursor-pointer items-center text-body font-semibold">
        {active > 0 ? t("titleActive", { count: active }) : t("title")}
      </summary>
      <div className="mt-3 flex flex-col gap-4">
        <CheckboxGroup
          legend={t("avoid")}
          columns={2}
          options={ALLERGEN_KEYS.map((k) => ({ value: k, label: td(`allergen.${k}`) }))}
          value={value.allergens as (typeof ALLERGEN_KEYS)[number][]}
          onChange={(allergens) => onChange({ ...value, allergens })}
        />
        <CheckboxGroup
          legend={t("only")}
          columns={2}
          options={DIETARY_KEYS.map((k) => ({ value: k, label: td(`dietary.${k}`) }))}
          value={value.dietary as (typeof DIETARY_KEYS)[number][]}
          onChange={(dietary) => onChange({ ...value, dietary })}
        />
        {active > 0 ? <Button onClick={() => onChange({ allergens: [], dietary: [] })}>{t("clear")}</Button> : null}
      </div>
    </details>
  );
}

/** The guest menu: categories with their items (FOH-06). */
export function MenuList({
  menu,
  canOrder,
  filtered,
  onPick,
}: {
  menu: PublicMenu;
  canOrder: boolean;
  filtered: boolean;
  onPick: (item: MenuItem) => void;
}) {
  const t = useTranslations("guestTable.menu");
  const td = useTranslations("diet");
  const money = useFormatMinor(menu.currency);

  const sections = menu.categories
    .map((category) => ({ category, items: menu.items.filter((i) => i.category_id === category.id) }))
    .filter((s) => s.items.length > 0);

  if (sections.length === 0) {
    return (
      <EmptyState
        icon={<ForkKnifeIcon className="size-10" />}
        title={filtered ? t("noMatchTitle") : t("emptyTitle")}
        body={filtered ? t("noMatchBody") : t("emptyBody")}
      />
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {sections.map(({ category, items }) => (
        <section key={category.id} aria-labelledby={`cat-${category.id}`} className="flex flex-col gap-2">
          <h2 id={`cat-${category.id}`} className="border-b border-border pb-2 text-h2 font-bold tracking-tight">
            {category.name}
          </h2>
          <ul className="flex flex-col gap-2">
            {items.map((item) => (
              <li key={item.id} className="flex flex-col gap-3 rounded-md border border-border bg-surface p-4 shadow-1">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex flex-col gap-1">
                    <span className="text-body-touch font-semibold">{item.name}</span>
                    {item.description ? <span className="text-label text-muted">{item.description}</span> : null}
                  </div>
                  <span className="tabular shrink-0 text-body-touch font-bold">{money(item.price.amount)}</span>
                </div>
                {item.allergens.length > 0 || item.dietary_tags.length > 0 ? (
                  <ul className="flex flex-wrap gap-1" aria-label={t("tags", { name: item.name })}>
                    {item.dietary_tags.map((tag) => (
                      <li key={tag}>
                        <Badge tone="success">{td(`dietary.${tag}`)}</Badge>
                      </li>
                    ))}
                    {item.allergens.map((a) => (
                      <li key={a}>
                        <Badge tone="warning">{t("contains", { allergen: td(`allergen.${a}`) })}</Badge>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {canOrder ? (
                  <div className="flex justify-end">
                    <Button
                      variant="secondary"
                      icon={item.available ? <PlusIcon aria-hidden weight="bold" className="size-5" /> : undefined}
                      disabled={!item.available}
                      aria-label={
                        item.available ? t("addNamed", { name: item.name }) : t("unavailableNamed", { name: item.name })
                      }
                      onClick={() => onPick(item)}
                    >
                      {item.available ? t("add") : t("unavailable")}
                    </Button>
                  </div>
                ) : !item.available ? (
                  <Badge tone="neutral">{t("unavailable")}</Badge>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
