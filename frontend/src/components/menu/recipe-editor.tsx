"use client";

import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  useIngredients,
  useRecipe,
  useSaveRecipe,
  type Ingredient,
  type Recipe,
  type RecipeOwner,
} from "@/lib/api/inventory";
import { foodCostBp, formatUnitCost, fromScaled, isDecimal, lineCostMinor, toScaled } from "@/lib/backoffice/decimal";
import { rowKey, useLocationMoney } from "@/lib/backoffice/forms";
import { useMinor } from "@/lib/surface";

import { FoodCostText } from "./food-cost";

export interface RecipeDraftLine {
  key: string;
  ingredient_id: string;
  quantity: string;
  yield_factor: string;
}

/** Unit cost per ingredient: the server's figure for saved lines (covers sub-recipes costed from
 * their own recipe), else the ingredient's current weighted-average cost. */
export function unitCostMap(ingredients: Ingredient[], recipe: Recipe | undefined): Map<string, string> {
  const map = new Map<string, string>();
  for (const ing of ingredients) map.set(ing.id, ing.stock?.avg_unit_cost ?? "0");
  for (const line of recipe?.lines ?? []) {
    if (toScaled(line.unit_cost, 6) > BigInt(0)) map.set(line.ingredient_id, line.unit_cost);
  }
  return map;
}

/** Live plate cost of the draft in minor units; invalid lines count as zero. */
export function draftPlateCost(lines: RecipeDraftLine[], costs: Map<string, string>): number {
  return lines.reduce((sum, line) => {
    if (!line.ingredient_id || !isDecimal(line.quantity) || !isValidYield(line.yield_factor)) return sum;
    return sum + lineCostMinor(line.quantity, line.yield_factor, costs.get(line.ingredient_id) ?? "0");
  }, 0);
}

export function isValidYield(text: string): boolean {
  if (!isDecimal(text)) return false;
  const scaled = toScaled(text, 4);
  return scaled > BigInt(0) && scaled <= BigInt(10_000);
}

/**
 * MNU-04: ingredient lines with quantity and yield, sub-recipes (prep items) as ingredients,
 * and a live theoretical plate cost from current weighted-average costs.
 */
export function RecipeEditor({
  locationId,
  owner,
  priceMinor,
  canEdit,
}: {
  locationId: string;
  owner: RecipeOwner;
  /** Item price, for food cost %. Omitted for prep recipes. */
  priceMinor?: number;
  canEdit: boolean;
}) {
  const t = useTranslations("menuAdmin");
  const recipe = useRecipe(locationId, owner);
  const ingredients = useIngredients(locationId);

  if (recipe.isPending || ingredients.isPending) {
    return (
      <Card>
        <CardHeader title={owner.kind === "prep" ? t("subRecipeTitle") : t("recipeTitle")} />
        <TableSkeleton rows={3} />
      </Card>
    );
  }
  if (recipe.isError || ingredients.isError) {
    const error = recipe.error ?? ingredients.error;
    return (
      <Card>
        <CardHeader title={owner.kind === "prep" ? t("subRecipeTitle") : t("recipeTitle")} />
        <LoadError
          error={error}
          onRetry={() => {
            void recipe.refetch();
            void ingredients.refetch();
          }}
        />
      </Card>
    );
  }
  return (
    <RecipeDraft
      key={JSON.stringify(recipe.data.lines.map((l) => [l.ingredient_id, l.quantity, l.yield_factor]))}
      locationId={locationId}
      owner={owner}
      recipe={recipe.data}
      ingredients={ingredients.data.filter((i) => !(owner.kind === "prep" && i.id === owner.id))}
      priceMinor={priceMinor}
      canEdit={canEdit}
    />
  );
}

function RecipeDraft({
  locationId,
  owner,
  recipe,
  ingredients,
  priceMinor,
  canEdit,
}: {
  locationId: string;
  owner: RecipeOwner;
  recipe: Recipe;
  ingredients: Ingredient[];
  priceMinor?: number;
  canEdit: boolean;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const minor = useMinor();
  const { currency, locale } = useLocationMoney();
  const save = useSaveRecipe(locationId);
  const [yieldQuantity, setYieldQuantity] = useState(trimZeros(recipe.yield_quantity));
  const [lines, setLines] = useState<RecipeDraftLine[]>(() =>
    recipe.lines.map((l) => ({
      key: rowKey(),
      ingredient_id: l.ingredient_id,
      quantity: trimZeros(l.quantity),
      yield_factor: trimZeros(l.yield_factor),
    })),
  );
  const [showErrors, setShowErrors] = useState(false);
  const costs = useMemo(() => unitCostMap(ingredients, recipe), [ingredients, recipe]);
  const byId = useMemo(() => new Map(ingredients.map((i) => [i.id, i])), [ingredients]);
  const plate = draftPlateCost(lines, costs);
  const isPrep = owner.kind === "prep";

  const update = (key: string, patch: Partial<RecipeDraftLine>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const lineErrors = (line: RecipeDraftLine): { ingredient?: string; quantity?: string; yield?: string } => ({
    ingredient: line.ingredient_id ? undefined : t("ingredientRequired"),
    quantity: isDecimal(line.quantity) && toScaled(line.quantity, 4) > BigInt(0) ? undefined : t("quantityInvalid"),
    yield: isValidYield(line.yield_factor) ? undefined : t("yieldInvalid"),
  });
  const yieldError =
    isPrep && !(isDecimal(yieldQuantity) && toScaled(yieldQuantity, 4) > BigInt(0)) ? t("quantityInvalid") : undefined;

  const submit = () => {
    setShowErrors(true);
    const invalid = lines.some((l) => Object.values(lineErrors(l)).some(Boolean)) || Boolean(yieldError);
    if (invalid) return;
    save.mutate(
      {
        owner,
        yield_quantity: isPrep ? yieldQuantity : "1",
        lines: lines.map((l) => ({
          ingredient_id: l.ingredient_id,
          quantity: l.quantity,
          yield_factor: l.yield_factor,
        })),
      },
      { onSuccess: () => toast({ tone: "success", title: t("recipeSaved") }) },
    );
  };

  const prepUnit = isPrep ? byId.get(owner.id)?.base_unit : undefined;

  return (
    <Card>
      <CardHeader
        title={isPrep ? t("subRecipeTitle") : t("recipeTitle")}
        description={isPrep ? t("subRecipeHelp") : t("recipeHelp")}
      />
      {isPrep ? (
        <div className="mb-4 max-w-xs">
          <Input
            label={t("batchYield")}
            helper={t("batchYieldHelp")}
            inputMode="decimal"
            value={yieldQuantity}
            onChange={(e) => setYieldQuantity(e.target.value)}
            error={showErrors ? yieldError : undefined}
            disabled={!canEdit}
          />
        </div>
      ) : null}
      {lines.length === 0 ? (
        <p className="mb-4 rounded-md border border-dashed border-border-strong p-6 text-center text-muted">
          {t("recipeEmpty")}
        </p>
      ) : (
        <Table className="mb-4">
          <THead>
            <Tr>
              <Th>{t("ingredient")}</Th>
              <Th>{t("quantity")}</Th>
              <Th>{t("yieldFactor")}</Th>
              <Th numeric>{t("lineCost")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {lines.map((line, index) => {
              const errors: ReturnType<typeof lineErrors> = showErrors ? lineErrors(line) : {};
              const ingredient = byId.get(line.ingredient_id);
              const valid = line.ingredient_id && isDecimal(line.quantity) && isValidYield(line.yield_factor);
              return (
                <Tr key={line.key} className="align-top">
                  <Td className="min-w-48 py-2">
                    <SelectField
                      label={t("ingredientN", { n: index + 1 })}
                      hideLabel
                      placeholder={t("chooseIngredient")}
                      value={line.ingredient_id}
                      onChange={(e) => update(line.key, { ingredient_id: e.target.value })}
                      error={errors.ingredient}
                      disabled={!canEdit}
                      options={ingredients.map((i) => ({
                        value: i.id,
                        label: i.is_prep ? t("prepOption", { name: i.name }) : i.name,
                      }))}
                    />
                  </Td>
                  <Td className="min-w-36 py-2">
                    <CellInput
                      label={t("quantityN", { n: index + 1 })}
                      inputMode="decimal"
                      value={line.quantity}
                      onChange={(e) => update(line.key, { quantity: e.target.value })}
                      error={errors.quantity}
                      disabled={!canEdit}
                      suffix={ingredient ? t(`units.${ingredient.base_unit}`) : undefined}
                    />
                  </Td>
                  <Td className="min-w-28 py-2">
                    <CellInput
                      label={t("yieldN", { n: index + 1 })}
                      inputMode="decimal"
                      value={line.yield_factor}
                      onChange={(e) => update(line.key, { yield_factor: e.target.value })}
                      error={errors.yield}
                      disabled={!canEdit}
                    />
                  </Td>
                  <Td numeric className="py-2 pt-4">
                    {valid ? (
                      <MoneyText
                        value={minor(
                          lineCostMinor(line.quantity, line.yield_factor, costs.get(line.ingredient_id) ?? "0"),
                        )}
                      />
                    ) : (
                      "—"
                    )}
                  </Td>
                  <Td className="py-2 text-right">
                    {canEdit ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("removeLine", { n: index + 1 })}
                        icon={<TrashIcon aria-hidden className="size-4" />}
                        onClick={() => setLines((ls) => ls.filter((l) => l.key !== line.key))}
                      />
                    ) : null}
                  </Td>
                </Tr>
              );
            })}
          </TBody>
        </Table>
      )}
      {canEdit ? (
        <Button
          size="sm"
          icon={<PlusIcon aria-hidden className="size-4" />}
          onClick={() =>
            setLines((ls) => [...ls, { key: rowKey(), ingredient_id: "", quantity: "", yield_factor: "1" }])
          }
        >
          {t("addIngredient")}
        </Button>
      ) : null}

      <dl
        className="mt-6 grid gap-4 rounded-md bg-surface-sunken p-4 sm:grid-cols-3"
        aria-live="polite"
        aria-label={t("costSummary")}
      >
        <div className="flex flex-col gap-1">
          <dt className="text-label text-muted">{isPrep ? t("batchCost") : t("plateCost")}</dt>
          <dd className="text-h2 font-semibold">
            <MoneyText value={minor(plate)} />
          </dd>
        </div>
        {isPrep && prepUnit && isDecimal(yieldQuantity) && toScaled(yieldQuantity, 4) > BigInt(0) ? (
          <div className="flex flex-col gap-1">
            <dt className="text-label text-muted">{t("costPerUnit", { unit: t(`units.${prepUnit}`) })}</dt>
            <dd className="text-h3 font-semibold tabular">
              {formatUnitCost(costPerUnitMinor(plate, yieldQuantity), currency, locale)}
            </dd>
          </div>
        ) : null}
        {!isPrep && priceMinor !== undefined ? (
          <div className="flex flex-col gap-1">
            <dt className="text-label text-muted">{t("foodCost")}</dt>
            <dd className="text-h2 font-semibold">
              <FoodCostText bp={foodCostBp(plate, priceMinor)} />
            </dd>
          </div>
        ) : null}
        <div className="flex flex-col gap-1">
          <dt className="text-label text-muted">{t("savedCost")}</dt>
          <dd className="text-body">
            <MoneyText value={recipe.plate_cost} />
          </dd>
        </div>
      </dl>
      <div className="mt-4">
        <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      </div>
      {canEdit ? (
        <div className="mt-4 flex justify-end">
          <Button variant="primary" loading={save.isPending} onClick={submit}>
            {t("saveRecipe")}
          </Button>
        </div>
      ) : null}
    </Card>
  );
}

/** "1.0000" → "1"; "0.9500" → "0.95". */
export function trimZeros(text: string): string {
  return text.includes(".") ? text.replace(/0+$/, "").replace(/\.$/, "") : text;
}

/** Batch cost ÷ batch yield, as a decimal string of minor units per base unit. */
export function costPerUnitMinor(plateMinor: number, yieldQuantity: string): string {
  return fromScaled((BigInt(plateMinor) * BigInt(10) ** BigInt(10)) / toScaled(yieldQuantity, 4), 6);
}
