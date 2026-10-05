"use client";

import { ArrowLeftIcon, MagnifyingGlassIcon, ProhibitIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { cn } from "@/lib/cn";
import { usePresentOnDisplay } from "@/lib/api/display";
import { useCatalog, usePosCheck, type Catalog } from "@/lib/api/orders";
import { useCan } from "@/lib/surface";

import { CheckPanel } from "./check-panel";
import { COURSES } from "./courses";
import { ClosedCheck } from "./closed-check";
import { ModifierSheet } from "./modifier-sheet";
import { UpsellStrip } from "./upsell-strip";
import { PaymentPanel } from "./payment-panel";
import { useCheckTitle, usePos } from "./pos-context";
import { categoryStripe } from "./category-colors";
import { ChoiceChips } from "./stepper";

type CatalogItem = Catalog["items"][number];

/** Order entry (POS-01) and payments (POS-04): category rail, item grid, check panel. */
export function OrderScreen({
  checkId,
  onBack,
  onOpenCheck,
}: {
  checkId: string;
  onBack: () => void;
  onOpenCheck: (checkId: string) => void;
}) {
  const t = useTranslations("pos.order");
  const tc = useTranslations("common");
  const { loc, queue, online } = usePos();
  const title = useCheckTitle();
  const catalog = useCatalog(loc);
  const { check, data: serverCheck, overlaid, isError, refetch } = usePosCheck(loc, checkId);
  const canPresent = useCan("display.present");
  // Counter orders mirror to the customer display (POS-11) once the server has the check.
  usePresentOnDisplay(loc, serverCheck, canPresent && online);
  const [categoryId, setCategoryId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [seat, setSeat] = useState<number | null>(null);
  const [course, setCourse] = useState<string>("auto");
  const [qty, setQty] = useState(1);
  const [modifierItem, setModifierItem] = useState<CatalogItem | null>(null);
  const [paying, setPaying] = useState(false);

  const categories = catalog.data?.categories ?? [];
  const activeCategory = categoryId ?? categories[0]?.id ?? null;
  const items = useMemo(() => {
    const all = catalog.data?.items ?? [];
    const q = search.trim().toLowerCase();
    if (q) return all.filter((i) => i.name.toLowerCase().includes(q));
    return all.filter((i) => i.category_id === activeCategory);
  }, [catalog.data, search, activeCategory]);

  if (!check) {
    if (isError) {
      return (
        <div className="flex flex-1 items-center justify-center p-6">
          <EmptyState
            icon={<ProhibitIcon className="size-10" />}
            title={t("loadError")}
            body={t("loadErrorBody")}
            action={
              <div className="flex gap-2">
                <Button onClick={onBack}>{t("backToTables")}</Button>
                <Button variant="primary" onClick={() => void refetch()}>
                  {tc("retry")}
                </Button>
              </div>
            }
          />
        </div>
      );
    }
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner label={tc("loading")} className="size-8" />
      </div>
    );
  }

  if (check.status !== "open") return <ClosedCheck check={check} onBack={onBack} />;

  // A counter order with nothing on it is dropped when you leave, so it doesn't linger as open.
  const leave = () => {
    const empty = check.items.every((i) => i.status === "removed") && check.paid_total.amount === 0;
    if (check.mode === "counter" && empty) queue.discardEmpty(check.id, check.table_label);
    onBack();
  };

  const isCounter = check.mode === "counter";
  const seatCount = Math.max(check.covers, ...check.items.map((i) => i.seat));
  const currentSeat = seat ?? (isCounter ? 0 : 1);
  const tableName = check.table_label;

  const add = (
    item: CatalogItem,
    picks?: { modifiers: { option_id: string; children?: { option_id: string }[] }[]; notes: string; allergy: string },
  ) => {
    queue.addItems(check.id, tableName, [
      {
        item_id: item.id,
        quantity: qty,
        seat: currentSeat,
        ...(course !== "auto" ? { course } : {}),
        ...(picks ? { modifiers: picks.modifiers, notes: picks.notes, allergy: picks.allergy } : {}),
      },
    ]);
    setQty(1);
  };

  const tapItem = (item: CatalogItem) => {
    if (item.is_86d) {
      toast({ tone: "error", title: t("is86d", { name: item.name }) });
      return;
    }
    if (item.modifier_group_ids.length) setModifierItem(item);
    else add(item);
  };

  return (
    <div className="flex min-h-0 flex-1">
      {/* Category rail (160 px) */}
      <nav
        aria-label={t("categories")}
        className="flex w-40 shrink-0 flex-col gap-2 overflow-y-auto border-r border-border bg-surface p-2"
      >
        <Button variant="ghost" icon={<ArrowLeftIcon aria-hidden weight="bold" className="size-5" />} onClick={leave}>
          {t("tables")}
        </Button>
        {categories.map((c, index) => {
          const active = !search && c.id === activeCategory;
          return (
            <button
              key={c.id}
              type="button"
              aria-pressed={active}
              className={cn(
                "relative flex min-h-14 w-full items-center overflow-hidden rounded-md border py-2 pr-3 pl-5 text-left text-body-touch font-semibold",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
                active
                  ? "border-brand bg-brand text-brand-fg shadow-1"
                  : "border-border bg-surface text-text hover:bg-surface-sunken",
              )}
              onClick={() => {
                setSearch("");
                setCategoryId(c.id);
                setPaying(false);
              }}
            >
              <span aria-hidden className={cn("absolute inset-y-0 left-0 w-2", categoryStripe(index))} />
              <span className="line-clamp-2">{c.name}</span>
            </button>
          );
        })}
      </nav>

      {/* Item grid or payment */}
      <section
        aria-label={paying ? t("payment") : t("items")}
        className="flex min-w-0 flex-1 flex-col gap-3 overflow-y-auto p-4"
      >
        {paying ? (
          <PaymentPanel check={check} overlaid={overlaid} onDone={() => setPaying(false)} onClosed={onBack} />
        ) : (
          <>
            <div className="flex flex-wrap items-end gap-3">
              <label className="relative flex min-w-48 flex-1 items-center">
                <span className="sr-only">{t("search")}</span>
                <MagnifyingGlassIcon aria-hidden className="absolute left-3 size-5 text-muted" />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder={t("searchPlaceholder")}
                  className="h-14 w-full rounded-md border border-border bg-surface pr-3 pl-10 text-body-touch shadow-1 focus-visible:outline-2 focus-visible:outline-focus"
                />
              </label>
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-3">
              {!isCounter ? (
                <ChipRow label={t("seat")}>
                  <ChoiceChips
                    label={t("seat")}
                    size="sm"
                    value={currentSeat}
                    onChange={setSeat}
                    options={[
                      { value: 0, label: t("shared") },
                      ...Array.from({ length: seatCount }, (_, i) => ({
                        value: i + 1,
                        label: t("seatN", { n: i + 1 }),
                      })),
                    ]}
                  />
                </ChipRow>
              ) : null}
              <ChipRow label={t("course")}>
                <ChoiceChips
                  label={t("course")}
                  size="sm"
                  value={course}
                  onChange={setCourse}
                  options={[
                    { value: "auto", label: t("courseAuto") },
                    ...COURSES.map((c) => ({ value: c, label: t(`courseName.${c}`) })),
                  ]}
                />
              </ChipRow>
              {isCounter ? (
                <ChipRow label={t("quantity")}>
                  <ChoiceChips
                    label={t("quantity")}
                    size="sm"
                    value={qty}
                    onChange={setQty}
                    options={[1, 2, 3, 4, 5, 6, 8, 10].map((n) => ({ value: n, label: t("times", { n }) }))}
                  />
                </ChipRow>
              ) : null}
            </div>
            <UpsellStrip check={check} catalog={catalog.data} onPick={tapItem} />
            {catalog.isPending && !catalog.data ? (
              <div className="flex justify-center p-10">
                <Spinner label={tc("loading")} className="size-8" />
              </div>
            ) : items.length === 0 ? (
              <p className="p-6 text-center text-muted">{search ? t("noMatches") : t("emptyCategory")}</p>
            ) : (
              <ul className="grid grid-cols-3 gap-3 xl:grid-cols-4 2xl:grid-cols-5">
                {items.map((item) => (
                  <li key={item.id}>
                    <ItemTile
                      item={item}
                      stripe={categoryStripe(categories.findIndex((c) => c.id === item.category_id))}
                      onTap={() => tapItem(item)}
                    />
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>

      <CheckPanel
        check={check}
        overlaid={overlaid}
        title={title(check)}
        catalog={catalog.data}
        paying={paying}
        onPay={() => setPaying(true)}
        onOpenCheck={onOpenCheck}
      />

      <ModifierSheet
        item={modifierItem}
        groups={catalog.data?.modifier_groups ?? []}
        onClose={() => setModifierItem(null)}
        onAdd={(picks) => {
          if (modifierItem) add(modifierItem, picks);
          setModifierItem(null);
        }}
      />
    </div>
  );
}

function ChipRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-2">
      <span aria-hidden className="text-label font-medium text-muted">
        {label}
      </span>
      {children}
    </div>
  );
}

/** MenuItemTile (Design System §4.8). 86'd items are dimmed, badged and not tappable. */
function ItemTile({ item, stripe, onTap }: { item: CatalogItem; stripe: string; onTap: () => void }) {
  const t = useTranslations("pos.order");
  return (
    <button
      type="button"
      onClick={onTap}
      disabled={item.is_86d}
      aria-label={item.is_86d ? t("itemUnavailable", { name: item.name }) : undefined}
      className={cn(
        "group relative flex h-28 w-full flex-col justify-between overflow-hidden rounded-md border border-border bg-surface p-3 pl-5 text-left shadow-1",
        "transition-colors hover:bg-surface-sunken active:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
        item.is_86d && "cursor-not-allowed opacity-50",
      )}
    >
      <span aria-hidden className={cn("absolute inset-y-0 left-0 w-2", item.is_86d ? "bg-border-strong" : stripe)} />
      <span className="line-clamp-2 text-body-touch leading-tight font-semibold">{item.name}</span>
      <span className="flex items-center justify-between gap-2">
        {item.is_86d ? <Badge tone="danger">{t("86")}</Badge> : <span />}
        <MoneyText value={item.price} className="text-h3 font-bold" />
      </span>
    </button>
  );
}
