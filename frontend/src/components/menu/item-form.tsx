"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CheckboxField, CheckboxGroup } from "@/components/ui/checkbox-field";
import { Input } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { SelectField } from "@/components/ui/select-field";
import { TextareaField } from "@/components/ui/textarea-field";
import {
  ALLERGENS,
  COURSES,
  DIETARY_TAGS,
  STATION_KEYS,
  type Allergen,
  type Course,
  type DietaryTag,
  type MenuCategory,
  type MenuItem,
  type MenuItemWrite,
  type ModifierGroup,
  type StationKey,
} from "@/lib/api/menu";
import type { TaxCategory } from "@/lib/api/settings";
import { formatBpPercent, formatMinorForInput, parseMoneyInput } from "@/lib/backoffice/decimal";
import { fieldError, useLocationMoney } from "@/lib/backoffice/forms";

export interface ItemFormValues {
  name: string;
  description: string;
  category_id: string;
  price: string;
  tax_category_id: string;
  image_url: string;
  allergens: Allergen[];
  dietary_tags: DietaryTag[];
  station: StationKey;
  course: Course;
  is_active: boolean;
  modifier_group_ids: string[];
}

export function itemToValues(item: MenuItem | undefined, currency: string, defaultCategory = ""): ItemFormValues {
  return {
    name: item?.name ?? "",
    description: item?.description ?? "",
    category_id: item?.category_id ?? defaultCategory,
    price: item ? formatMinorForInput(item.price.amount, currency) : "",
    tax_category_id: item?.tax_category_id ?? "",
    image_url: item?.image_url ?? "",
    allergens: item?.allergens ?? [],
    dietary_tags: item?.dietary_tags ?? [],
    station: item?.station ?? "none",
    course: item?.course ?? "main",
    is_active: item?.is_active ?? true,
    modifier_group_ids: item?.modifier_group_ids ?? [],
  };
}

type Errors = Partial<Record<"name" | "category_id" | "price" | "image_url", string>>;

/** Validates on the client (the server validates again) and builds the API body. */
export function validateItem(
  values: ItemFormValues,
  currency: string,
  messages: { nameRequired: string; categoryRequired: string; priceInvalid: string; imageInvalid: string },
): { errors: Errors; body: MenuItemWrite | null } {
  const errors: Errors = {};
  if (!values.name.trim()) errors.name = messages.nameRequired;
  if (!values.category_id) errors.category_id = messages.categoryRequired;
  const price = parseMoneyInput(values.price, currency);
  if (price === null) errors.price = messages.priceInvalid;
  const image = values.image_url.trim();
  if (image && !/^https?:\/\/\S+$/.test(image)) errors.image_url = messages.imageInvalid;
  if (Object.keys(errors).length || price === null) return { errors, body: null };
  return {
    errors,
    body: {
      name: values.name.trim(),
      description: values.description.trim(),
      category_id: values.category_id,
      price: { amount: price, currency },
      tax_category_id: values.tax_category_id || null,
      image_url: image,
      allergens: values.allergens,
      dietary_tags: values.dietary_tags,
      station: values.station,
      course: values.course,
      is_active: values.is_active,
      modifier_group_ids: values.modifier_group_ids,
    },
  };
}

/** MNU-02 item editor: everything except the per-location price and the recipe. */
export function ItemForm({
  initial,
  categories,
  taxCategories,
  modifierGroups,
  canEdit,
  pending,
  error,
  submitLabel,
  onSubmit,
}: {
  initial: ItemFormValues;
  categories: MenuCategory[];
  taxCategories: TaxCategory[];
  modifierGroups: ModifierGroup[];
  canEdit: boolean;
  pending: boolean;
  error: unknown;
  submitLabel: string;
  onSubmit: (body: MenuItemWrite) => void;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const { currency, symbol, locale } = useLocationMoney();
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState<Errors>({});
  const set = <K extends keyof ItemFormValues>(key: K, value: ItemFormValues[K]) =>
    setValues((v) => ({ ...v, [key]: value }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const result = validateItem(values, currency, {
      nameRequired: t("nameRequired"),
      categoryRequired: t("categoryRequired"),
      priceInvalid: t("priceInvalid"),
      imageInvalid: t("imageInvalid"),
    });
    setErrors(result.errors);
    if (result.body) onSubmit(result.body);
  };

  const ratePct = (rate: number) => formatBpPercent(rate, locale, 3);

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-6">
      <Card>
        <CardHeader title={t("detailsTitle")} />
        <fieldset disabled={!canEdit} className="grid gap-4 md:grid-cols-2">
          <Input
            label={t("name")}
            value={values.name}
            onChange={(e) => set("name", e.target.value)}
            error={errors.name ?? fieldError(error, "name")}
            required
            maxLength={120}
          />
          <SelectField
            label={t("category")}
            placeholder={t("chooseCategory")}
            value={values.category_id}
            onChange={(e) => set("category_id", e.target.value)}
            error={errors.category_id ?? fieldError(error, "category_id")}
            options={categories.map((c) => ({ value: c.id, label: c.name }))}
          />
          <div className="md:col-span-2">
            <TextareaField
              label={t("descriptionField")}
              value={values.description}
              onChange={(e) => set("description", e.target.value)}
            />
          </div>
          <MoneyInput
            label={t("basePrice")}
            symbol={symbol}
            value={values.price}
            onChange={(e) => set("price", e.target.value)}
            helper={t("basePriceHelp")}
            error={errors.price ?? fieldError(error, "price")}
          />
          <SelectField
            label={t("taxCategory")}
            placeholder={t("noTaxCategory")}
            value={values.tax_category_id}
            onChange={(e) => set("tax_category_id", e.target.value)}
            error={fieldError(error, "tax_category_id")}
            options={taxCategories.map((c) => ({ value: c.id, label: `${c.name} (${ratePct(c.rate_bp)})` }))}
          />
          <SelectField
            label={t("station")}
            value={values.station}
            onChange={(e) => set("station", e.target.value as StationKey)}
            helper={t("stationHelp")}
            options={STATION_KEYS.map((s) => ({ value: s, label: t(`stations.${s}`) }))}
          />
          <SelectField
            label={t("course")}
            value={values.course}
            onChange={(e) => set("course", e.target.value as Course)}
            options={COURSES.map((c) => ({ value: c, label: t(`courses.${c}`) }))}
          />
          <div className="md:col-span-2">
            <Input
              label={t("photoUrl")}
              type="url"
              value={values.image_url}
              onChange={(e) => set("image_url", e.target.value)}
              helper={t("photoUrlHelp")}
              error={errors.image_url ?? fieldError(error, "image_url")}
            />
          </div>
          <CheckboxField
            label={t("activeField")}
            description={t("activeHelp")}
            checked={values.is_active}
            onChange={(e) => set("is_active", e.target.checked)}
          />
        </fieldset>
      </Card>

      <Card>
        <CardHeader title={t("allergensTitle")} description={t("allergensHelp")} />
        <div className="grid gap-6 lg:grid-cols-2">
          <CheckboxGroup
            legend={t("allergens")}
            options={ALLERGENS.map((a) => ({ value: a, label: t(`allergenNames.${a}`) }))}
            value={values.allergens}
            onChange={(next) => set("allergens", next)}
            disabled={!canEdit}
          />
          <CheckboxGroup
            legend={t("dietaryTags")}
            options={DIETARY_TAGS.map((d) => ({ value: d, label: t(`dietaryNames.${d}`) }))}
            value={values.dietary_tags}
            onChange={(next) => set("dietary_tags", next)}
            disabled={!canEdit}
          />
        </div>
      </Card>

      <Card>
        <CardHeader title={t("modifiersTitle")} description={t("modifiersHelp")} />
        {modifierGroups.length === 0 ? (
          <p className="text-muted">{t("noModifierGroups")}</p>
        ) : (
          <CheckboxGroup
            legend={t("modifierGroups")}
            options={modifierGroups.map((g) => ({ value: g.id, label: g.name }))}
            value={values.modifier_group_ids}
            onChange={(next) => set("modifier_group_ids", next)}
            disabled={!canEdit}
          />
        )}
      </Card>

      <FormError error={error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      {canEdit ? (
        <div className="flex justify-end">
          <Button type="submit" variant="primary" loading={pending}>
            {submitLabel}
          </Button>
        </div>
      ) : null}
    </form>
  );
}
