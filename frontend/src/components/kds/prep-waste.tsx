"use client";

import { CheckSquareIcon, ClipboardTextIcon, SquareIcon, TrashIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useCallback, useId, useMemo, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import {
  WASTE_REASONS,
  kdsPrepActions,
  parseQuantity,
  useIngredients,
  useKdsPrepSync,
  useMenuItems,
  usePrepTasks,
  useWasteLog,
  type WasteEntry,
  type WasteReason,
} from "@/lib/api/kds-prep";
import { cn } from "@/lib/cn";
import { useCan, useMoney } from "@/lib/surface";

/** KDS-06: today's prep list with check-off, and the waste log (which depletes inventory). */
export function PrepWaste({ locationId }: { locationId: string }) {
  return (
    <div className="grid flex-1 grid-cols-2 items-start gap-4 p-4">
      <PrepList locationId={locationId} />
      <WasteLog locationId={locationId} />
    </div>
  );
}

function formatQuantity(value: string): string {
  return String(Number(value));
}

function PrepList({ locationId }: { locationId: string }) {
  const t = useTranslations("kdsPrep");
  const tc = useTranslations("common");
  const prep = usePrepTasks(locationId);
  const done = prep.tasks.filter(({ task }) => task.done_at).length;

  return (
    <Card className="flex flex-col gap-2 p-4">
      <CardHeader
        className="mb-2"
        title={<span className="text-h2">{t("prepTitle")}</span>}
        description={prep.tasks.length ? t("prepProgress", { done, total: prep.tasks.length }) : t("prepDescription")}
      />
      {prep.isPending ? (
        <Spinner label={tc("loading")} className="size-8 self-center" />
      ) : prep.isError ? (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-danger">{t("prepLoadError")}</p>
          <Button onClick={() => void prep.refetch()}>{tc("retry")}</Button>
        </div>
      ) : prep.tasks.length === 0 ? (
        <div className="flex flex-col items-center gap-2 py-8 text-center">
          <ClipboardTextIcon aria-hidden weight="bold" className="size-12 text-muted" />
          <p className="text-h3 font-semibold">{t("prepEmpty")}</p>
          <p className="text-muted">{t("prepEmptyBody")}</p>
        </div>
      ) : (
        <ul className="flex flex-col gap-2" aria-label={t("prepTitle")}>
          {prep.tasks.map(({ task, syncing }) => {
            const isDone = Boolean(task.done_at);
            const Icon = isDone ? CheckSquareIcon : SquareIcon;
            return (
              <li key={task.id}>
                <button
                  type="button"
                  role="checkbox"
                  aria-checked={isDone}
                  onClick={() =>
                    kdsPrepActions.setPrepDone(
                      locationId,
                      task.id,
                      !isDone,
                      t(isDone ? "outboxUndo" : "outboxDone", { name: task.ingredient_name }),
                    )
                  }
                  className={cn(
                    "flex min-h-16 w-full items-center gap-3 rounded-md border border-border px-4 py-2 text-left text-kds-item",
                    "hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
                    isDone && "text-muted",
                  )}
                >
                  <Icon
                    aria-hidden
                    weight={isDone ? "fill" : "bold"}
                    className={cn("size-8 shrink-0", isDone && "text-success")}
                  />
                  <span className="flex flex-1 flex-col">
                    <span className={cn("font-semibold", isDone && "line-through")}>{task.ingredient_name}</span>
                    {task.note ? <span className="text-body-touch text-muted">{task.note}</span> : null}
                  </span>
                  <span className="tabular font-bold">
                    {t("quantity", { quantity: formatQuantity(task.quantity), unit: task.base_unit })}
                  </span>
                  {syncing ? <Badge tone="warning">{t("syncing")}</Badge> : null}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

interface WasteOption {
  key: string;
  kind: "item" | "ingredient";
  id: string;
  name: string;
  unit: string | null;
}

function WasteLog({ locationId }: { locationId: string }) {
  const t = useTranslations("kdsPrep");
  const tc = useTranslations("common");
  const format = useFormatter();
  const money = useMoney();
  const canViewInventory = useCan("inventory.view");
  const menu = useMenuItems(locationId);
  const prep = usePrepTasks(locationId);
  const ingredients = useIngredients(locationId, canViewInventory);
  const log = useWasteLog(locationId, canViewInventory);
  const [loggedHere, setLoggedHere] = useState<WasteEntry[]>([]);
  useKdsPrepSync(
    locationId,
    useCallback((entry: WasteEntry) => setLoggedHere((rows) => [entry, ...rows].slice(0, 20)), []),
  );

  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<WasteOption | null>(null);
  const [quantity, setQuantity] = useState("");
  const [reason, setReason] = useState<WasteReason | null>(null);
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState<{ item?: string; quantity?: string; reason?: string }>({});
  const reasonId = useId();
  const itemId = useId();

  const options = useMemo<WasteOption[]>(() => {
    const result: WasteOption[] = menu.items.map(({ item }) => ({
      key: `item:${item.id}`,
      kind: "item",
      id: item.id,
      name: item.name,
      unit: null,
    }));
    const seen = new Set<string>();
    const ingredientRows = canViewInventory
      ? (ingredients.data ?? []).map((i) => ({ id: i.id, name: i.name, unit: i.base_unit }))
      : prep.tasks.map(({ task }) => ({ id: task.ingredient_id, name: task.ingredient_name, unit: task.base_unit }));
    for (const row of ingredientRows) {
      if (seen.has(row.id)) continue;
      seen.add(row.id);
      result.push({ key: `ingredient:${row.id}`, kind: "ingredient", ...row });
    }
    return result;
  }, [menu.items, ingredients.data, prep.tasks, canViewInventory]);

  const needle = search.trim().toLowerCase();
  const visible = options.filter((o) => !needle || o.name.toLowerCase().includes(needle)).slice(0, 30);
  const nameOf = (body: { item_id?: string | null; ingredient_id?: string | null }) =>
    options.find((o) => o.id === (body.item_id ?? body.ingredient_id))?.name ?? "";

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const qty = parseQuantity(quantity);
    const next = {
      item: selected ? undefined : t("wastePickItem"),
      quantity: qty ? undefined : t("wasteInvalidQuantity"),
      reason: reason ? undefined : t("wastePickReason"),
    };
    setErrors(next);
    if (!selected || !qty || !reason) return;
    kdsPrepActions.logWaste(
      locationId,
      {
        item_id: selected.kind === "item" ? selected.id : null,
        ingredient_id: selected.kind === "ingredient" ? selected.id : null,
        quantity: qty,
        reason,
        note: note.trim(),
      },
      t("outboxWaste", { name: selected.name }),
    );
    toast({ tone: "success", title: t("wasteQueued", { name: selected.name }) });
    setSelected(null);
    setQuantity("");
    setReason(null);
    setNote("");
    setSearch("");
  };

  const recent: WasteEntry[] = canViewInventory ? (log.data ?? []).slice(0, 10) : loggedHere;

  return (
    <Card className="flex flex-col gap-4 p-4">
      <CardHeader
        className="mb-0"
        title={<span className="text-h2">{t("wasteTitle")}</span>}
        description={t("wasteDescription")}
      />
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <fieldset className="flex flex-col gap-2" aria-describedby={errors.item ? `${itemId}-err` : undefined}>
          <legend className="mb-1 text-label font-medium">{t("wasteItem")}</legend>
          <Input label={t("wasteSearch")} type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
          {menu.isPending ? (
            <Spinner label={tc("loading")} className="size-6" />
          ) : menu.isError ? (
            <p role="alert" className="text-danger">
              {t("itemsLoadError")}
            </p>
          ) : (
            <div className="flex max-h-72 flex-col gap-1 overflow-y-auto rounded-sm border border-border p-1">
              {visible.length === 0 ? <p className="p-2 text-muted">{t("noMatch")}</p> : null}
              {visible.map((option) => (
                <label
                  key={option.key}
                  className={cn(
                    "flex min-h-14 cursor-pointer items-center gap-3 rounded-sm px-3",
                    selected?.key === option.key ? "bg-surface-sunken font-semibold" : "hover:bg-surface-sunken",
                  )}
                >
                  <input
                    type="radio"
                    name="waste-item"
                    className="size-5 accent-primary"
                    checked={selected?.key === option.key}
                    onChange={() => setSelected(option)}
                  />
                  <span className="flex-1">{option.name}</span>
                  <span className="text-label text-muted">
                    {option.kind === "item" ? t("kindItem") : t("kindIngredient", { unit: option.unit ?? "" })}
                  </span>
                </label>
              ))}
            </div>
          )}
          {errors.item ? (
            <p id={`${itemId}-err`} className="text-caption text-danger">
              {errors.item}
            </p>
          ) : null}
        </fieldset>

        <Input
          label={selected?.unit ? t("wasteQuantityUnit", { unit: selected.unit }) : t("wasteQuantity")}
          inputMode="decimal"
          value={quantity}
          onChange={(e) => setQuantity(e.target.value)}
          error={errors.quantity}
        />

        <fieldset className="flex flex-col gap-2" aria-describedby={errors.reason ? `${reasonId}-err` : undefined}>
          <legend className="mb-1 text-label font-medium">{t("wasteReason")}</legend>
          <div className="grid grid-cols-2 gap-2">
            {WASTE_REASONS.map((value) => (
              <label
                key={value}
                className={cn(
                  "flex min-h-14 cursor-pointer items-center gap-3 rounded-md border px-3",
                  reason === value ? "border-primary bg-surface-sunken font-semibold" : "border-border-strong",
                )}
              >
                <input
                  type="radio"
                  name="waste-reason"
                  className="size-5 accent-primary"
                  checked={reason === value}
                  onChange={() => setReason(value)}
                />
                {t(`reason.${value}`)}
              </label>
            ))}
          </div>
          {errors.reason ? (
            <p id={`${reasonId}-err`} className="text-caption text-danger">
              {errors.reason}
            </p>
          ) : null}
        </fieldset>

        <Input label={t("wasteNote")} value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />

        <Button
          type="submit"
          variant="primary"
          size="xl"
          fullWidth
          icon={<TrashIcon aria-hidden weight="bold" className="size-5" />}
        >
          {t("wasteSubmit")}
        </Button>
      </form>

      <section aria-labelledby={`${itemId}-recent`} className="flex flex-col gap-2">
        <h3 id={`${itemId}-recent`} className="text-h3 font-semibold">
          {canViewInventory ? t("recentWaste") : t("loggedHere")}
        </h3>
        {log.isError ? (
          <p role="alert" className="text-danger">
            {t("wasteLoadError")}
          </p>
        ) : null}
        {log.pendingWaste.length === 0 && recent.length === 0 ? <p className="text-muted">{t("recentEmpty")}</p> : null}
        <ul className="flex flex-col divide-y divide-border" data-testid="kds-waste-recent">
          {log.pendingWaste.map(({ id, body }) => (
            <li key={id} className="flex items-center justify-between gap-3 py-2">
              <span>
                {t("wasteLine", {
                  name: nameOf(body),
                  quantity: formatQuantity(body.quantity),
                  reason: t(`reason.${body.reason}`),
                })}
              </span>
              <Badge tone="warning">{t("syncing")}</Badge>
            </li>
          ))}
          {recent.map((entry) => (
            <li key={entry.id} className="flex items-center justify-between gap-3 py-2">
              <span>
                {t("wasteLine", {
                  name: entry.name,
                  quantity: formatQuantity(entry.quantity),
                  reason: t(`reason.${entry.reason}`),
                })}
              </span>
              <span className="flex items-center gap-3 text-label text-muted">
                <span className="tabular">{money(entry.cost)}</span>
                <time dateTime={entry.created_at}>
                  {format.dateTime(new Date(entry.created_at), { timeStyle: "short" })}
                </time>
              </span>
            </li>
          ))}
        </ul>
      </section>
    </Card>
  );
}
