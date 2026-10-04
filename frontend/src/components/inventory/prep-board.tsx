"use client";

import { CookingPotIcon, PlusIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { toast } from "@/components/ui/toast";
import {
  useAddPrepTask,
  useIngredients,
  usePrepTasks,
  useProduceBatch,
  useSetPrepTaskDone,
  type Ingredient,
  type PrepTask,
} from "@/lib/api/inventory";
import { formatQuantity } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { useSurface } from "@/lib/surface";

import { isPositiveQuantity } from "./po-math";

/** Today's date in the location's time zone (the business day before cutoff is close enough). */
function todayIn(timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(
      new Date(),
    );
  } catch {
    return new Date().toISOString().slice(0, 10);
  }
}

/** INV-06 / KDS-06: the day's prep list and producing batches of prep items. */
export function PrepBoard({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const { location } = useSurface();
  const [day, setDay] = useState(() => todayIn(location.timezone));
  const tasks = usePrepTasks(locationId, day);
  const ingredients = useIngredients(locationId);
  const prepItems = (ingredients.data ?? []).filter((i) => i.is_prep);
  const [producing, setProducing] = useState<PrepTask | null>(null);

  return (
    <section className="flex flex-col gap-6">
      <SectionToolbar
        title={t("prepTitle")}
        description={t("prepHelp")}
        actions={
          <div className="w-44">
            <Input
              label={t("businessDay")}
              type="date"
              value={day}
              onChange={(e) => e.target.value && setDay(e.target.value)}
            />
          </div>
        }
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title={t("prepListTitle")} />
          {tasks.isPending ? (
            <TableSkeleton rows={3} />
          ) : tasks.isError ? (
            <LoadError error={tasks.error} onRetry={() => void tasks.refetch()} />
          ) : tasks.data.length === 0 ? (
            <EmptyState
              icon={<CookingPotIcon className="size-10" />}
              title={t("prepEmptyTitle")}
              body={t("prepEmptyBody")}
            />
          ) : (
            <ul className="flex flex-col divide-y divide-border">
              {tasks.data.map((task) => (
                <PrepTaskRow key={task.id} locationId={locationId} task={task} onProduce={() => setProducing(task)} />
              ))}
            </ul>
          )}
          <AddTaskForm locationId={locationId} day={day} prepItems={prepItems} />
        </Card>
        <ProduceForm
          key={producing?.id ?? "free"}
          locationId={locationId}
          prepItems={prepItems}
          loading={ingredients.isPending}
          task={producing}
          onDone={() => setProducing(null)}
        />
      </div>
    </section>
  );
}

function PrepTaskRow({ locationId, task, onProduce }: { locationId: string; task: PrepTask; onProduce: () => void }) {
  const t = useTranslations("inventoryAdmin");
  const { locale } = useLocationMoney();
  const setDone = useSetPrepTaskDone(locationId);
  const unit = t(`units.${task.base_unit as Ingredient["base_unit"]}`);
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2">
      <CheckboxField
        label={t("prepTaskLabel", { qty: formatQuantity(task.quantity, locale), unit, name: task.ingredient_name })}
        description={task.note || undefined}
        checked={task.done_at !== null}
        disabled={setDone.isPending}
        onChange={(e) =>
          setDone.mutate(
            { taskId: task.id, done: e.target.checked },
            { onError: (error) => toast({ tone: "error", title: error.message }) },
          )
        }
      />
      <span className="flex items-center gap-2">
        {task.source !== "manual" ? <Badge tone="ai">{task.source}</Badge> : null}
        {task.done_at === null ? (
          <Button size="sm" variant="ghost" onClick={onProduce}>
            {t("produce")}
          </Button>
        ) : null}
      </span>
    </li>
  );
}

function AddTaskForm({ locationId, day, prepItems }: { locationId: string; day: string; prepItems: Ingredient[] }) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const add = useAddPrepTask(locationId);
  const [ingredientId, setIngredientId] = useState("");
  const [quantity, setQuantity] = useState("");
  const [note, setNote] = useState("");
  const [showErrors, setShowErrors] = useState(false);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setShowErrors(true);
    if (!ingredientId || !isPositiveQuantity(quantity)) return;
    add.mutate(
      { business_day: day, ingredient_id: ingredientId, quantity, note: note.trim() },
      {
        onSuccess: () => {
          setShowErrors(false);
          setIngredientId("");
          setQuantity("");
          setNote("");
        },
      },
    );
  };
  const unit = prepItems.find((i) => i.id === ingredientId)?.base_unit;
  return (
    <form onSubmit={submit} noValidate className="mt-4 flex flex-col gap-3 border-t border-border pt-4">
      <h3 className="text-h3 font-semibold">{t("addPrepTask")}</h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField
          label={t("prepItem")}
          placeholder={t("choosePrepItem")}
          value={ingredientId}
          onChange={(e) => setIngredientId(e.target.value)}
          error={showErrors && !ingredientId ? t("ingredientRequired") : undefined}
          options={prepItems.map((i) => ({ value: i.id, label: i.name }))}
        />
        <Input
          label={unit ? t("quantityWithUnit", { unit: t(`units.${unit}`) }) : t("quantity")}
          inputMode="decimal"
          value={quantity}
          onChange={(e) => setQuantity(e.target.value)}
          error={showErrors && !isPositiveQuantity(quantity) ? t("quantityInvalid") : undefined}
        />
      </div>
      <Input label={t("note")} value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />
      <FormError error={add.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <Button
        type="submit"
        className="self-end"
        icon={<PlusIcon aria-hidden className="size-4" />}
        loading={add.isPending}
      >
        {t("addToList")}
      </Button>
    </form>
  );
}

function ProduceForm({
  locationId,
  prepItems,
  loading,
  task,
  onDone,
}: {
  locationId: string;
  prepItems: Ingredient[];
  loading: boolean;
  task: PrepTask | null;
  onDone: () => void;
}) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const format = useFormatter();
  const produce = useProduceBatch(locationId);
  const [ingredientId, setIngredientId] = useState(task?.ingredient_id ?? "");
  const [quantity, setQuantity] = useState(task ? task.quantity.replace(/\.?0+$/, "") : "");
  const [showErrors, setShowErrors] = useState(false);
  const unit = prepItems.find((i) => i.id === ingredientId)?.base_unit;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setShowErrors(true);
    if (!ingredientId || !isPositiveQuantity(quantity)) return;
    produce.mutate(
      { ingredient_id: ingredientId, quantity, task_id: task?.id ?? null },
      {
        onSuccess: (batch) => {
          toast({
            tone: "success",
            title: t("batchProduced"),
            description: batch.expires_at
              ? t("batchExpires", { when: format.dateTime(new Date(batch.expires_at), { dateStyle: "medium" }) })
              : undefined,
          });
          setShowErrors(false);
          setQuantity("");
          onDone();
        },
      },
    );
  };

  return (
    <Card>
      <CardHeader title={t("produceTitle")} description={t("produceHelp")} />
      {loading ? (
        <TableSkeleton rows={2} />
      ) : prepItems.length === 0 ? (
        <p className="text-muted">{t("noPrepItems")}</p>
      ) : (
        <form onSubmit={submit} noValidate className="flex flex-col gap-3">
          <SelectField
            label={t("prepItem")}
            placeholder={t("choosePrepItem")}
            value={ingredientId}
            onChange={(e) => setIngredientId(e.target.value)}
            error={showErrors && !ingredientId ? t("ingredientRequired") : undefined}
            options={prepItems.map((i) => ({ value: i.id, label: i.name }))}
          />
          <Input
            label={unit ? t("quantityWithUnit", { unit: t(`units.${unit}`) }) : t("quantity")}
            inputMode="decimal"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
            error={showErrors && !isPositiveQuantity(quantity) ? t("quantityInvalid") : undefined}
          />
          <FormError
            error={produce.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
          <Button type="submit" variant="primary" className="self-end" loading={produce.isPending}>
            {t("produceBatch")}
          </Button>
        </form>
      )}
    </Card>
  );
}
