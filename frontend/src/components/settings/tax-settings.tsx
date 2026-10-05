"use client";

import { PencilSimpleIcon, PercentIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useSaveTaxCategory, useTaxCategories, type TaxCategory } from "@/lib/api/settings";
import { bpToPercentText, formatBpPercent, percentTextToBp } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { useCan, useSurface } from "@/lib/surface";

/** POS-06: tax categories and this location's rate for each. */
export function TaxSettings({ locationId }: { locationId: string }) {
  const t = useTranslations("settingsAdmin");
  const canEdit = useCan("menu.edit");
  const { location } = useSurface();
  const { locale } = useLocationMoney();
  const categories = useTaxCategories(locationId);
  const [editing, setEditing] = useState<string | null>(null);

  return (
    <section className="flex flex-col gap-4">
      <SectionToolbar title={t("taxesTitle")} description={t("taxesHelp")} />
      <p className="rounded-md bg-info-bg p-3 text-label text-info">
        {location.prices_include_tax ? t("pricesIncludeTax") : t("pricesExcludeTax")}
      </p>
      {categories.isPending ? (
        <TableSkeleton rows={3} />
      ) : categories.isError ? (
        <LoadError error={categories.error} onRetry={() => void categories.refetch()} />
      ) : categories.data.length === 0 ? (
        <EmptyState
          icon={<PercentIcon className="size-10" />}
          title={t("taxesEmptyTitle")}
          body={t("taxesEmptyBody")}
        />
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th numeric>{t("rate")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {categories.data.map((c) =>
              editing === c.id ? (
                <Tr key={c.id}>
                  <Td colSpan={3} className="py-2">
                    <TaxForm locationId={locationId} category={c} onDone={() => setEditing(null)} />
                  </Td>
                </Tr>
              ) : (
                <Tr key={c.id}>
                  <Td className="font-medium">{c.name}</Td>
                  <Td numeric>{formatBpPercent(c.rate_bp, locale, 3)}</Td>
                  <Td className="text-right">
                    {canEdit ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                        aria-label={t("editNamed", { name: c.name })}
                        onClick={() => setEditing(c.id)}
                      >
                        {t("edit")}
                      </Button>
                    ) : null}
                  </Td>
                </Tr>
              ),
            )}
          </TBody>
        </Table>
      )}
      {canEdit ? (
        <Card>
          <h3 className="mb-4 text-h3 font-semibold tracking-tight">{t("addTaxCategory")}</h3>
          <TaxForm locationId={locationId} category={null} onDone={() => undefined} />
        </Card>
      ) : null}
    </section>
  );
}

function TaxForm({
  locationId,
  category,
  onDone,
}: {
  locationId: string;
  category: TaxCategory | null;
  onDone: () => void;
}) {
  const t = useTranslations("settingsAdmin");
  const tc = useTranslations("common");
  const save = useSaveTaxCategory(locationId);
  const [name, setName] = useState(category?.name ?? "");
  const [rate, setRate] = useState(category ? bpToPercentText(category.rate_bp) : "");
  const [errors, setErrors] = useState<{ name?: string; rate?: string }>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const bp = percentTextToBp(rate);
    const next = {
      name: name.trim() ? undefined : t("nameRequired"),
      rate: bp === null || bp > 10_000 ? t("rateInvalid") : undefined,
    };
    setErrors(next);
    if (next.name || next.rate || bp === null) return;
    save.mutate(
      { id: category?.id, name: name.trim(), rate_bp: bp },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("taxSaved", { name: saved.name }) });
          if (!category) {
            setName("");
            setRate("");
          }
          onDone();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-2">
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-48 flex-1">
          <CellInput
            label={t("taxName")}
            placeholder={t("taxName")}
            value={name}
            onChange={(e) => setName(e.target.value)}
            error={errors.name}
          />
        </div>
        <div className="w-32">
          <CellInput
            label={t("ratePercent")}
            placeholder="0.00"
            inputMode="decimal"
            value={rate}
            suffix="%"
            onChange={(e) => setRate(e.target.value)}
            error={errors.rate}
          />
        </div>
        <Button
          type="submit"
          variant={category ? "primary" : "secondary"}
          loading={save.isPending}
          icon={category ? undefined : <PlusIcon aria-hidden className="size-4" />}
        >
          {category ? t("save") : t("add")}
        </Button>
        {category ? <Button onClick={onDone}>{tc("cancel")}</Button> : null}
      </div>
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
    </form>
  );
}
