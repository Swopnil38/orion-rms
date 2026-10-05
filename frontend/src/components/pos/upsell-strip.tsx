"use client";

import { SparkleIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { MoneyText } from "@/components/ui/money";
import { ACTIVE_STATUSES } from "@/lib/api/pos-offline";
import type { Catalog, Check } from "@/lib/api/orders";
import { recordUpsellAccepted, useUpsell, type UpsellSuggestion } from "@/lib/api/sage";
import { cn } from "@/lib/cn";

import { usePos } from "./pos-context";

type CatalogItem = Catalog["items"][number];

/** Most suggestions shown at once: the strip is a nudge, not a second menu. */
const MAX_SHOWN = 4;

/**
 * Suggestions that can actually be tapped: still on the menu, not 86'd, and not the item that
 * triggered them. Order from the server (strongest pairing first) is kept.
 */
export function usableSuggestions(
  suggestions: readonly UpsellSuggestion[],
  items: readonly CatalogItem[],
): { suggestion: UpsellSuggestion; item: CatalogItem }[] {
  const byId = new Map(items.map((i) => [i.id, i]));
  const shown: { suggestion: UpsellSuggestion; item: CatalogItem }[] = [];
  const seen = new Set<string>();
  for (const suggestion of suggestions) {
    const item = byId.get(suggestion.item_id);
    if (!item || item.is_86d || seen.has(item.id)) continue;
    seen.add(item.id);
    shown.push({ suggestion, item });
    if (shown.length === MAX_SHOWN) break;
  }
  return shown;
}

/**
 * POS-10: "goes well with" for what is on the check, one tap to add. It needs the network and
 * stays out of the way when offline, switched off for the location, or empty: ordering never
 * waits on it.
 */
export function UpsellStrip({
  check,
  catalog,
  onPick,
}: {
  check: Check;
  catalog: Catalog | undefined;
  onPick: (item: CatalogItem) => void;
}) {
  const t = useTranslations("pos.upsell");
  const { loc, online } = usePos();
  const onCheck = check.items.filter((i) => ACTIVE_STATUSES.has(i.status)).map((i) => i.item_id);
  const query = useUpsell(loc, onCheck, online && check.status === "open");
  if (!catalog || !query.data?.enabled) return null;
  const shown = usableSuggestions(query.data.suggestions, catalog.items);
  if (shown.length === 0) return null;
  return (
    <section aria-label={t("title")} className="flex flex-col gap-2 rounded-md bg-ai-bg p-3">
      <h2 className="flex items-center gap-2 text-label font-semibold text-ai">
        <SparkleIcon aria-hidden weight="fill" className="size-4" />
        {t("title")}
      </h2>
      <ul className="flex flex-wrap gap-2">
        {shown.map(({ suggestion, item }) => (
          <li key={item.id}>
            <button
              type="button"
              aria-label={t("add", { name: item.name, because: suggestion.because_name })}
              title={suggestion.reason}
              onClick={() => {
                recordUpsellAccepted(loc, {
                  checkId: check.id,
                  itemId: suggestion.because_item_id,
                  suggestedItemId: item.id,
                });
                onPick(item);
              }}
              className={cn(
                "flex min-h-14 flex-col items-start justify-center rounded-md border border-border bg-surface px-4 text-left",
                "hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
              )}
            >
              <span className="text-body font-semibold">{item.name}</span>
              <span className="flex items-center gap-2 text-caption text-muted">
                <MoneyText value={item.price} />
                <span>{t("because", { name: suggestion.because_name })}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
