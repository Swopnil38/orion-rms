"use client";

import { ArrowLeftIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { RecipeEditor, trimZeros } from "@/components/menu/recipe-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { CheckboxField, CheckboxGroup } from "@/components/ui/checkbox-field";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SelectField } from "@/components/ui/select-field";
import { toast } from "@/components/ui/toast";
import {
  BASE_UNITS,
  INGREDIENT_CATEGORIES,
  useIngredient,
  useSaveIngredient,
  useSetStockSettings,
  useSuppliers,
  useZones,
  type BaseUnit,
  type IngredientCategory,
  type IngredientDetail,
  type IngredientWrite,
  type Supplier,
} from "@/lib/api/inventory";
import { ALLERGENS, type Allergen } from "@/lib/api/menu";
import { formatQuantity, formatUnitCost, isDecimal, toScaled } from "@/lib/backoffice/decimal";
import { fieldError, rowKey, useLocationMoney } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

import { LedgerTable } from "./ledger-table";

interface UnitDraft {
  key: string;
  id?: string;
  name: string;
  base_quantity: string;
  supplier_id: string;
}

/** INV-01: create or edit an ingredient; INV-02 ledger and cost history; MNU-04 sub-recipe. */
export function IngredientEditor({ locationId, ingredientId }: { locationId: string; ingredientId: string | null }) {
  if (ingredientId === null) return <NewIngredient locationId={locationId} />;
  return <ExistingIngredient locationId={locationId} ingredientId={ingredientId} key={ingredientId} />;
}

function BackLink({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  return (
    <Button asChild variant="ghost" size="sm">
      <Link href={`/m/${locationId}/inventory`}>
        <ArrowLeftIcon aria-hidden className="size-4" />
        {t("backToStock")}
      </Link>
    </Button>
  );
}

function NewIngredient({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const router = useRouter();
  const suppliers = useSuppliers(locationId);
  const save = useSaveIngredient(locationId);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-3">
        <BackLink locationId={locationId} />
        <h2 className="text-h2 font-semibold">{t("newIngredient")}</h2>
      </div>
      {suppliers.isPending ? (
        <TableSkeleton rows={6} />
      ) : suppliers.isError ? (
        <LoadError error={suppliers.error} onRetry={() => void suppliers.refetch()} />
      ) : (
        <IngredientForm
          ingredient={null}
          suppliers={suppliers.data}
          canEdit
          pending={save.isPending}
          error={save.error}
          onSubmit={(body) =>
            save.mutate(
              { body },
              {
                onSuccess: (created) => {
                  toast({ tone: "success", title: t("ingredientSaved", { name: created.name }) });
                  router.replace(`/m/${locationId}/inventory/ingredients/${created.id}`);
                },
              },
            )
          }
        />
      )}
    </div>
  );
}

function ExistingIngredient({ locationId, ingredientId }: { locationId: string; ingredientId: string }) {
  const t = useTranslations("inventoryAdmin");
  const canEdit = useCan("inventory.edit");
  const { currency, locale } = useLocationMoney();
  const ingredient = useIngredient(locationId, ingredientId);
  const suppliers = useSuppliers(locationId);
  const save = useSaveIngredient(locationId);

  if (ingredient.isPending || suppliers.isPending) return <TableSkeleton rows={8} />;
  if (ingredient.isError || suppliers.isError)
    return (
      <LoadError
        error={ingredient.error ?? suppliers.error}
        onRetry={() => {
          void ingredient.refetch();
          void suppliers.refetch();
        }}
      />
    );
  const data = ingredient.data;
  const unit = t(`units.${data.base_unit}`);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <BackLink locationId={locationId} />
        <h2 className="text-h2 font-semibold">{data.name}</h2>
        {data.is_prep ? <Badge tone="info">{t("prepBadge")}</Badge> : null}
        {data.below_reorder ? <Badge tone="warning">{t("belowReorder")}</Badge> : null}
      </div>
      <dl className="grid gap-4 rounded-md border border-border bg-surface p-4 sm:grid-cols-3">
        <div>
          <dt className="text-label text-muted">{t("onHand")}</dt>
          <dd className="text-h2 font-semibold tabular">
            {t("qtyUnit", { qty: formatQuantity(data.stock?.on_hand ?? "0", locale), unit })}
          </dd>
        </div>
        <div>
          <dt className="text-label text-muted">{t("avgCost")}</dt>
          <dd className="text-h3 font-semibold tabular">
            {t("perUnit", { cost: formatUnitCost(data.stock?.avg_unit_cost ?? "0", currency, locale), unit })}
          </dd>
        </div>
        <div>
          <dt className="text-label text-muted">{t("lastCost")}</dt>
          <dd className="text-h3 font-semibold tabular">
            {t("perUnit", { cost: formatUnitCost(data.stock?.last_unit_cost ?? "0", currency, locale), unit })}
          </dd>
        </div>
      </dl>
      <IngredientForm
        key={JSON.stringify(data.purchase_units)}
        ingredient={data}
        suppliers={suppliers.data}
        canEdit={canEdit}
        pending={save.isPending}
        error={save.error}
        onSubmit={(body) =>
          save.mutate(
            { id: data.id, body },
            { onSuccess: (saved) => toast({ tone: "success", title: t("ingredientSaved", { name: saved.name }) }) },
          )
        }
      />
      <StockSettings locationId={locationId} ingredient={data} canEdit={canEdit} />
      {data.is_prep ? (
        <RecipeEditor locationId={locationId} owner={{ kind: "prep", id: data.id }} canEdit={canEdit} />
      ) : null}
      <Card>
        <CardHeader title={t("ledgerTitle")} description={t("ledgerHelp")} />
        <LedgerTable movements={data.movements} baseUnit={data.base_unit} />
      </Card>
      <Card>
        <CardHeader title={t("costHistoryTitle")} description={t("costHistoryHelp")} />
        <LedgerTable movements={data.cost_history} baseUnit={data.base_unit} />
      </Card>
    </div>
  );
}

function IngredientForm({
  ingredient,
  suppliers,
  canEdit,
  pending,
  error,
  onSubmit,
}: {
  ingredient: IngredientDetail | null;
  suppliers: Supplier[];
  canEdit: boolean;
  pending: boolean;
  error: unknown;
  onSubmit: (body: IngredientWrite) => void;
}) {
  const t = useTranslations("inventoryAdmin");
  const tm = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const [name, setName] = useState(ingredient?.name ?? "");
  const [category, setCategory] = useState<IngredientCategory>(ingredient?.category ?? "produce");
  const [baseUnit, setBaseUnit] = useState<BaseUnit>(ingredient?.base_unit ?? "g");
  const [allergens, setAllergens] = useState<Allergen[]>(
    (ingredient?.allergens ?? []).filter((a): a is Allergen => (ALLERGENS as readonly string[]).includes(a)),
  );
  const [isPrep, setIsPrep] = useState(ingredient?.is_prep ?? false);
  const [shelfLife, setShelfLife] = useState(ingredient?.shelf_life_days ? String(ingredient.shelf_life_days) : "");
  const [supplierId, setSupplierId] = useState(ingredient?.preferred_supplier_id ?? "");
  const [units, setUnits] = useState<UnitDraft[]>(() =>
    (ingredient?.purchase_units ?? []).map((u) => ({
      key: rowKey(),
      id: u.id,
      name: u.name,
      base_quantity: trimZeros(u.base_quantity),
      supplier_id: u.supplier_id ?? "",
    })),
  );
  const [errors, setErrors] = useState<{ name?: string; shelfLife?: string; units: Record<string, string> }>({
    units: {},
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next: typeof errors = { units: {} };
    if (!name.trim()) next.name = t("nameRequired");
    if (shelfLife && !/^[1-9]\d*$/.test(shelfLife)) next.shelfLife = t("wholeDaysRequired");
    for (const u of units) {
      if (!u.name.trim() || !isDecimal(u.base_quantity) || toScaled(u.base_quantity, 4) <= BigInt(0))
        next.units[u.key] = t("unitInvalid");
    }
    setErrors(next);
    if (next.name || next.shelfLife || Object.keys(next.units).length) return;
    onSubmit({
      name: name.trim(),
      category,
      base_unit: baseUnit,
      allergens,
      is_prep: isPrep,
      shelf_life_days: shelfLife ? Number(shelfLife) : null,
      preferred_supplier_id: supplierId || null,
      purchase_units: units.map((u) => ({
        ...(u.id ? { id: u.id } : {}),
        name: u.name.trim(),
        base_quantity: u.base_quantity,
        supplier_id: u.supplier_id || null,
      })),
    });
  };

  const supplierOptions = suppliers.map((s) => ({ value: s.id, label: s.name }));

  return (
    <form onSubmit={submit} noValidate>
      <Card>
        <CardHeader title={t("detailsTitle")} />
        <fieldset disabled={!canEdit} className="flex flex-col gap-6">
          <div className="grid gap-4 md:grid-cols-3">
            <Input
              label={t("name")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              error={errors.name ?? fieldError(error, "name")}
            />
            <SelectField
              label={t("category")}
              value={category}
              onChange={(e) => setCategory(e.target.value as IngredientCategory)}
              options={INGREDIENT_CATEGORIES.map((c) => ({ value: c, label: t(`categories.${c}`) }))}
            />
            <SelectField
              label={t("baseUnit")}
              value={baseUnit}
              onChange={(e) => setBaseUnit(e.target.value as BaseUnit)}
              helper={t("baseUnitHelp")}
              error={fieldError(error, "base_unit")}
              options={BASE_UNITS.map((u) => ({ value: u, label: t(`unitNames.${u}`) }))}
            />
            <SelectField
              label={t("preferredSupplier")}
              placeholder={t("noSupplier")}
              value={supplierId}
              onChange={(e) => setSupplierId(e.target.value)}
              options={supplierOptions}
            />
            <Input
              label={t("shelfLife")}
              inputMode="numeric"
              value={shelfLife}
              onChange={(e) => setShelfLife(e.target.value)}
              helper={t("shelfLifeHelp")}
              error={errors.shelfLife ?? fieldError(error, "shelf_life_days")}
            />
            <div className="flex items-end">
              <CheckboxField
                label={t("isPrep")}
                description={t("isPrepHelp")}
                checked={isPrep}
                onChange={(e) => setIsPrep(e.target.checked)}
              />
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <h3 className="text-h3 font-semibold">{t("purchaseUnits")}</h3>
            <p className="text-label text-muted">{t("purchaseUnitsHelp", { unit: t(`units.${baseUnit}`) })}</p>
            {units.map((u, index) => (
              <div key={u.key} className="grid items-start gap-2 sm:grid-cols-[2fr_1fr_2fr_auto]">
                <CellInput
                  label={t("unitNameN", { n: index + 1 })}
                  placeholder={t("unitNamePlaceholder")}
                  value={u.name}
                  onChange={(e) =>
                    setUnits((us) => us.map((x) => (x.key === u.key ? { ...x, name: e.target.value } : x)))
                  }
                  error={errors.units[u.key]}
                />
                <CellInput
                  label={t("unitQuantityN", { n: index + 1 })}
                  inputMode="decimal"
                  value={u.base_quantity}
                  suffix={t(`units.${baseUnit}`)}
                  onChange={(e) =>
                    setUnits((us) => us.map((x) => (x.key === u.key ? { ...x, base_quantity: e.target.value } : x)))
                  }
                />
                <SelectField
                  label={t("unitSupplierN", { n: index + 1 })}
                  hideLabel
                  placeholder={t("anySupplier")}
                  value={u.supplier_id}
                  onChange={(e) =>
                    setUnits((us) => us.map((x) => (x.key === u.key ? { ...x, supplier_id: e.target.value } : x)))
                  }
                  options={supplierOptions}
                />
                {canEdit ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="mt-1"
                    aria-label={t("removeUnit", { n: index + 1 })}
                    icon={<TrashIcon aria-hidden className="size-4" />}
                    onClick={() => setUnits((us) => us.filter((x) => x.key !== u.key))}
                  />
                ) : null}
              </div>
            ))}
            {canEdit ? (
              <Button
                size="sm"
                className="self-start"
                icon={<PlusIcon aria-hidden className="size-4" />}
                onClick={() =>
                  setUnits((us) => [...us, { key: rowKey(), name: "", base_quantity: "", supplier_id: "" }])
                }
              >
                {t("addPurchaseUnit")}
              </Button>
            ) : null}
          </div>

          <CheckboxGroup
            legend={t("allergens")}
            columns={3}
            options={ALLERGENS.map((a) => ({ value: a, label: tm(`allergenNames.${a}`) }))}
            value={allergens}
            onChange={setAllergens}
            disabled={!canEdit}
          />
        </fieldset>
        <div className="mt-4">
          <FormError error={error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
        </div>
        {canEdit ? (
          <div className="mt-4 flex justify-end">
            <Button type="submit" variant="primary" loading={pending}>
              {ingredient ? t("saveIngredient") : t("createIngredient")}
            </Button>
          </div>
        ) : null}
      </Card>
    </form>
  );
}

/** Location stock settings: storage zone, par level and reorder point. */
function StockSettings({
  locationId,
  ingredient,
  canEdit,
}: {
  locationId: string;
  ingredient: IngredientDetail;
  canEdit: boolean;
}) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const zones = useZones(locationId);
  const save = useSetStockSettings(locationId);
  const [zoneId, setZoneId] = useState(ingredient.stock?.storage_zone_id ?? "");
  const [par, setPar] = useState(trimZeros(ingredient.stock?.par_level ?? "0"));
  const [reorder, setReorder] = useState(trimZeros(ingredient.stock?.reorder_point ?? "0"));
  const [showErrors, setShowErrors] = useState(false);
  const unit = t(`units.${ingredient.base_unit}`);
  const parError = isDecimal(par) ? undefined : t("quantityInvalid");
  const reorderError = isDecimal(reorder) ? undefined : t("quantityInvalid");

  return (
    <Card>
      <CardHeader title={t("stockSettingsTitle")} description={t("stockSettingsHelp")} />
      <fieldset disabled={!canEdit} className="grid gap-4 md:grid-cols-3">
        <SelectField
          label={t("zone")}
          placeholder={t("noZone")}
          value={zoneId}
          onChange={(e) => setZoneId(e.target.value)}
          options={(zones.data ?? []).map((z) => ({ value: z.id ?? "", label: z.name }))}
        />
        <Input
          label={t("parWithUnit", { unit })}
          inputMode="decimal"
          value={par}
          onChange={(e) => setPar(e.target.value)}
          error={showErrors ? parError : undefined}
        />
        <Input
          label={t("reorderWithUnit", { unit })}
          inputMode="decimal"
          value={reorder}
          onChange={(e) => setReorder(e.target.value)}
          error={showErrors ? reorderError : undefined}
        />
      </fieldset>
      <div className="mt-4">
        <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      </div>
      {canEdit ? (
        <div className="mt-4 flex justify-end">
          <Button
            variant="primary"
            loading={save.isPending}
            onClick={() => {
              setShowErrors(true);
              if (parError || reorderError) return;
              save.mutate(
                {
                  ingredientId: ingredient.id,
                  storage_zone_id: zoneId || null,
                  par_level: par,
                  reorder_point: reorder,
                },
                { onSuccess: () => toast({ tone: "success", title: t("stockSettingsSaved") }) },
              );
            }}
          >
            {t("saveStockSettings")}
          </Button>
        </div>
      ) : null}
    </Card>
  );
}
