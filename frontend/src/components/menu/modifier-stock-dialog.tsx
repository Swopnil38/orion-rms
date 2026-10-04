"use client";

import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { CellInput } from "@/components/ui/cell-input";
import { Dialog } from "@/components/ui/dialog";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SelectField } from "@/components/ui/select-field";
import { toast } from "@/components/ui/toast";
import {
  useIngredients,
  useModifierAdjustments,
  useSaveModifierAdjustments,
  type Ingredient,
} from "@/lib/api/inventory";
import { isDecimal, toScaled } from "@/lib/backoffice/decimal";
import { rowKey } from "@/lib/backoffice/forms";

import { trimZeros } from "./recipe-editor";

interface Line {
  key: string;
  ingredient_id: string;
  quantity: string;
}

/** MNU-03: what a modifier option adds to or removes from stock ("add bacon" → +30 g bacon). */
export function ModifierStockDialog({
  locationId,
  optionId,
  optionName,
  onClose,
}: {
  locationId: string;
  optionId: string;
  optionName: string;
  onClose: () => void;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const adjustments = useModifierAdjustments(locationId, optionId);
  const ingredients = useIngredients(locationId);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t("stockUseTitle", { name: optionName })}
      description={t("stockUseHelp")}
      closeLabel={tc("close")}
    >
      {adjustments.isPending || ingredients.isPending ? (
        <TableSkeleton rows={2} />
      ) : adjustments.isError || ingredients.isError ? (
        <LoadError error={adjustments.error ?? ingredients.error} onRetry={() => void adjustments.refetch()} />
      ) : (
        <AdjustmentForm
          locationId={locationId}
          optionId={optionId}
          initial={adjustments.data.adjustments.map((a) => ({
            key: rowKey(),
            ingredient_id: a.ingredient_id,
            quantity: trimZeros(a.quantity),
          }))}
          ingredients={ingredients.data}
          onDone={onClose}
        />
      )}
    </Dialog>
  );
}

function AdjustmentForm({
  locationId,
  optionId,
  initial,
  ingredients,
  onDone,
}: {
  locationId: string;
  optionId: string;
  initial: Line[];
  ingredients: Ingredient[];
  onDone: () => void;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const save = useSaveModifierAdjustments(locationId);
  const [lines, setLines] = useState<Line[]>(initial);
  const [showErrors, setShowErrors] = useState(false);
  const byId = new Map(ingredients.map((i) => [i.id, i]));
  const errorFor = (l: Line) =>
    !l.ingredient_id
      ? t("ingredientRequired")
      : !isDecimal(l.quantity, { allowNegative: true }) || toScaled(l.quantity, 4) === BigInt(0)
        ? t("adjustmentInvalid")
        : undefined;

  const submit = () => {
    setShowErrors(true);
    if (lines.some(errorFor)) return;
    save.mutate(
      { optionId, adjustments: lines.map((l) => ({ ingredient_id: l.ingredient_id, quantity: l.quantity })) },
      {
        onSuccess: () => {
          toast({ tone: "success", title: t("stockUseSaved") });
          onDone();
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-3">
      {lines.length === 0 ? <p className="text-muted">{t("noStockUse")}</p> : null}
      {lines.map((l, index) => (
        <div key={l.key} className="flex items-start gap-2">
          <div className="flex-1">
            <SelectField
              label={t("ingredientN", { n: index + 1 })}
              hideLabel
              placeholder={t("chooseIngredient")}
              value={l.ingredient_id}
              onChange={(e) =>
                setLines((ls) => ls.map((x) => (x.key === l.key ? { ...x, ingredient_id: e.target.value } : x)))
              }
              options={ingredients.map((i) => ({ value: i.id, label: i.name }))}
            />
          </div>
          <div className="w-36">
            <CellInput
              label={t("quantityN", { n: index + 1 })}
              inputMode="decimal"
              value={l.quantity}
              suffix={byId.get(l.ingredient_id) ? t(`units.${byId.get(l.ingredient_id)!.base_unit}`) : undefined}
              onChange={(e) =>
                setLines((ls) => ls.map((x) => (x.key === l.key ? { ...x, quantity: e.target.value } : x)))
              }
              error={showErrors ? errorFor(l) : undefined}
            />
          </div>
          <Button
            size="sm"
            variant="ghost"
            className="mt-1"
            aria-label={t("removeLine", { n: index + 1 })}
            icon={<TrashIcon aria-hidden className="size-4" />}
            onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}
          />
        </div>
      ))}
      <p className="text-caption text-muted">{t("adjustmentHelp")}</p>
      <Button
        size="sm"
        className="self-start"
        icon={<PlusIcon aria-hidden className="size-4" />}
        onClick={() => setLines((ls) => [...ls, { key: rowKey(), ingredient_id: "", quantity: "" }])}
      >
        {t("addIngredient")}
      </Button>
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button variant="primary" loading={save.isPending} onClick={submit}>
          {t("saveStockUse")}
        </Button>
      </div>
    </div>
  );
}
