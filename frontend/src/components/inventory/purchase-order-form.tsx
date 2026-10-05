"use client";

import { ArrowLeftIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import { useCreatePurchaseOrder, useIngredients, useSuppliers, type Ingredient } from "@/lib/api/inventory";
import { formatMinorForInput, parseMoneyInput } from "@/lib/backoffice/decimal";
import { fieldError, rowKey, useLocationMoney } from "@/lib/backoffice/forms";
import { useMinor } from "@/lib/surface";

import { isPositiveQuantity, lineTotalMinor, suggestedUnitPrice } from "./po-math";

interface LineDraft {
  key: string;
  ingredientId: string;
  purchaseUnitId: string;
  quantity: string;
  unitPrice: string;
}

/** INV-04: create a draft purchase order for a supplier. */
export function PurchaseOrderForm({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const suppliers = useSuppliers(locationId);
  const ingredients = useIngredients(locationId);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-3">
        <Button asChild variant="ghost" size="sm">
          <Link href={`/m/${locationId}/inventory/purchase-orders`}>
            <ArrowLeftIcon aria-hidden className="size-4" />
            {t("backToPurchaseOrders")}
          </Link>
        </Button>
        <h2 className="text-h1 font-bold tracking-tight">{t("newPurchaseOrder")}</h2>
      </div>
      {suppliers.isPending || ingredients.isPending ? (
        <TableSkeleton rows={6} />
      ) : suppliers.isError || ingredients.isError ? (
        <LoadError
          error={suppliers.error ?? ingredients.error}
          onRetry={() => {
            void suppliers.refetch();
            void ingredients.refetch();
          }}
        />
      ) : suppliers.data.length === 0 ? (
        <p className="rounded-md border border-dashed border-border-strong p-6 text-center text-muted">
          {t("needSupplierFirst")}{" "}
          <Link className="underline" href={`/m/${locationId}/inventory/suppliers`}>
            {t("tabSuppliers")}
          </Link>
        </p>
      ) : (
        <Draft locationId={locationId} suppliers={suppliers.data} ingredients={ingredients.data} />
      )}
    </div>
  );
}

function Draft({
  locationId,
  suppliers,
  ingredients,
}: {
  locationId: string;
  suppliers: { id: string; name: string }[];
  ingredients: Ingredient[];
}) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const router = useRouter();
  const minor = useMinor();
  const { currency, symbol } = useLocationMoney();
  const create = useCreatePurchaseOrder(locationId);
  const [supplierId, setSupplierId] = useState(suppliers.length === 1 ? suppliers[0]!.id : "");
  const [expectedOn, setExpectedOn] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<LineDraft[]>([
    { key: rowKey(), ingredientId: "", purchaseUnitId: "", quantity: "", unitPrice: "" },
  ]);
  const [showErrors, setShowErrors] = useState(false);
  const byId = useMemo(() => new Map(ingredients.map((i) => [i.id, i])), [ingredients]);

  // Preferred-supplier ingredients first, so the usual items are at the top of the list.
  const ingredientOptions = useMemo(
    () =>
      [...ingredients]
        .sort(
          (a, b) =>
            Number(b.preferred_supplier_id === supplierId) - Number(a.preferred_supplier_id === supplierId) ||
            a.name.localeCompare(b.name),
        )
        .map((i) => ({ value: i.id, label: i.name })),
    [ingredients, supplierId],
  );

  const update = (key: string, patch: Partial<LineDraft>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const pickIngredient = (key: string, ingredientId: string) => {
    const ingredient = byId.get(ingredientId);
    const unit = ingredient?.purchase_units.find((u) => !u.supplier_id || u.supplier_id === supplierId);
    const unitId = unit?.id ?? "";
    update(key, {
      ingredientId,
      purchaseUnitId: unitId,
      unitPrice: formatMinorForInput(suggestedUnitPrice(ingredient, unitId), currency),
    });
  };

  const errorsFor = (l: LineDraft) => ({
    ingredient: l.ingredientId ? undefined : t("ingredientRequired"),
    quantity: isPositiveQuantity(l.quantity) ? undefined : t("quantityInvalid"),
    price: parseMoneyInput(l.unitPrice, currency) === null ? t("moneyInvalid") : undefined,
  });

  const total = lines.reduce(
    (sum, l) => sum + lineTotalMinor(l.quantity, parseMoneyInput(l.unitPrice, currency) ?? 0),
    0,
  );

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setShowErrors(true);
    if (!supplierId || lines.length === 0 || lines.some((l) => Object.values(errorsFor(l)).some(Boolean))) return;
    create.mutate(
      {
        supplier_id: supplierId,
        expected_on: expectedOn || null,
        notes: notes.trim(),
        lines: lines.map((l) => ({
          ingredient_id: l.ingredientId,
          purchase_unit_id: l.purchaseUnitId || null,
          quantity: l.quantity,
          unit_price: { amount: parseMoneyInput(l.unitPrice, currency) ?? 0, currency },
        })),
      },
      {
        onSuccess: (order) => {
          toast({ tone: "success", title: t("poCreated", { number: order.number }) });
          router.replace(`/m/${locationId}/inventory/purchase-orders/${order.id}`);
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-6">
      <Card>
        <CardHeader title={t("detailsTitle")} />
        <div className="grid gap-4 md:grid-cols-3">
          <SelectField
            label={t("supplier")}
            placeholder={t("chooseSupplier")}
            value={supplierId}
            onChange={(e) => setSupplierId(e.target.value)}
            error={showErrors && !supplierId ? t("supplierRequired") : fieldError(create.error, "supplier_id")}
            options={suppliers.map((s) => ({ value: s.id, label: s.name }))}
          />
          <Input
            label={t("expectedOn")}
            type="date"
            value={expectedOn}
            onChange={(e) => setExpectedOn(e.target.value)}
          />
          <div className="md:col-span-3">
            <TextareaField label={t("notes")} value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />
          </div>
        </div>
      </Card>
      <Card>
        <CardHeader title={t("lines")} />
        {showErrors && lines.length === 0 ? (
          <p role="alert" className="mb-2 text-caption text-danger">
            {t("linesRequired")}
          </p>
        ) : null}
        <Table className="mb-4">
          <THead>
            <Tr>
              <Th>{t("ingredient")}</Th>
              <Th>{t("unit")}</Th>
              <Th>{t("quantity")}</Th>
              <Th>{t("unitPrice")}</Th>
              <Th numeric>{t("lineTotal")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {lines.map((l, index) => {
              const errors: { ingredient?: string; quantity?: string; price?: string } = showErrors ? errorsFor(l) : {};
              const ingredient = byId.get(l.ingredientId);
              return (
                <Tr key={l.key} className="align-top">
                  <Td className="min-w-48 py-2">
                    <SelectField
                      label={t("ingredientN", { n: index + 1 })}
                      hideLabel
                      placeholder={t("chooseIngredient")}
                      value={l.ingredientId}
                      onChange={(e) => pickIngredient(l.key, e.target.value)}
                      error={errors.ingredient}
                      options={ingredientOptions}
                    />
                  </Td>
                  <Td className="min-w-36 py-2">
                    <SelectField
                      label={t("unitN", { n: index + 1 })}
                      hideLabel
                      value={l.purchaseUnitId}
                      disabled={!ingredient}
                      onChange={(e) =>
                        update(l.key, {
                          purchaseUnitId: e.target.value,
                          unitPrice: formatMinorForInput(suggestedUnitPrice(ingredient, e.target.value), currency),
                        })
                      }
                      options={[
                        { value: "", label: ingredient ? t(`units.${ingredient.base_unit}`) : "—" },
                        ...(ingredient?.purchase_units ?? []).map((u) => ({ value: u.id ?? "", label: u.name })),
                      ]}
                    />
                  </Td>
                  <Td className="min-w-28 py-2">
                    <CellInput
                      label={t("quantityN", { n: index + 1 })}
                      inputMode="decimal"
                      value={l.quantity}
                      onChange={(e) => update(l.key, { quantity: e.target.value })}
                      error={errors.quantity}
                    />
                  </Td>
                  <Td className="min-w-32 py-2">
                    <CellInput
                      label={t("unitPriceN", { n: index + 1 })}
                      leading={symbol}
                      inputMode="decimal"
                      value={l.unitPrice}
                      onChange={(e) => update(l.key, { unitPrice: e.target.value })}
                      error={errors.price}
                    />
                  </Td>
                  <Td numeric className="py-2 pt-4">
                    <MoneyText value={minor(lineTotalMinor(l.quantity, parseMoneyInput(l.unitPrice, currency) ?? 0))} />
                  </Td>
                  <Td className="py-2 text-right">
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("removeLine", { n: index + 1 })}
                      icon={<TrashIcon aria-hidden className="size-4" />}
                      onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}
                    />
                  </Td>
                </Tr>
              );
            })}
          </TBody>
        </Table>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button
            size="sm"
            icon={<PlusIcon aria-hidden className="size-4" />}
            onClick={() =>
              setLines((ls) => [
                ...ls,
                { key: rowKey(), ingredientId: "", purchaseUnitId: "", quantity: "", unitPrice: "" },
              ])
            }
          >
            {t("addLine")}
          </Button>
          <p className="text-h3 font-semibold">
            {t("total")}: <MoneyText value={minor(total)} />
          </p>
        </div>
      </Card>
      <FormError error={create.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end">
        <Button type="submit" variant="primary" loading={create.isPending}>
          {t("createPurchaseOrder")}
        </Button>
      </div>
    </form>
  );
}
