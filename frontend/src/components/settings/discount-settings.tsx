"use client";

import { PlusIcon, TagIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { MoneyInput } from "@/components/ui/money-input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useDiscounts, useSaveDiscount, type Discount, type DiscountKind } from "@/lib/api/settings";
import {
  bpToPercentText,
  formatBpPercent,
  formatMinorForInput,
  parseMoneyInput,
  percentTextToBp,
} from "@/lib/backoffice/decimal";
import { fieldError, useLocationMoney } from "@/lib/backoffice/forms";
import { useCan, useMinor } from "@/lib/surface";

/** POS-05: configured discounts (% or amount, check or item level) and whether they need a manager. */
export function DiscountSettings({ locationId }: { locationId: string }) {
  const t = useTranslations("settingsAdmin");
  const canEdit = useCan("orders.manage_settings");
  const minor = useMinor();
  const { locale } = useLocationMoney();
  const discounts = useDiscounts(locationId);
  const [editing, setEditing] = useState<Discount | "new" | null>(null);
  const action = canEdit ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newDiscount")}
    </Button>
  ) : null;

  return (
    <section>
      <SectionToolbar title={t("discountsTitle")} description={t("discountsHelp")} actions={action} />
      {discounts.isPending ? (
        <TableSkeleton rows={3} />
      ) : discounts.isError ? (
        <LoadError error={discounts.error} onRetry={() => void discounts.refetch()} />
      ) : discounts.data.length === 0 ? (
        <EmptyState
          icon={<TagIcon className="size-10" />}
          title={t("discountsEmptyTitle")}
          body={t("discountsEmptyBody")}
          action={action}
        />
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th numeric>{t("value")}</Th>
              <Th>{t("appliesTo")}</Th>
              <Th>{t("status")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {discounts.data.map((d) => (
              <Tr key={d.id}>
                <Td className="font-medium">{d.name}</Td>
                <Td numeric>
                  {d.kind === "percent" ? formatBpPercent(d.value, locale) : <MoneyText value={minor(d.value)} />}
                </Td>
                <Td>{t(`appliesToOptions.${d.applies_to}`)}</Td>
                <Td>
                  <span className="flex flex-wrap gap-1">
                    {d.is_active ? <Badge tone="success">{t("active")}</Badge> : <Badge>{t("inactive")}</Badge>}
                    {d.requires_approval ? <Badge tone="warning">{t("needsManager")}</Badge> : null}
                  </span>
                </Td>
                <Td className="text-right">
                  {canEdit ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("editNamed", { name: d.name })}
                      onClick={() => setEditing(d)}
                    >
                      {t("edit")}
                    </Button>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newDiscount") : (editing?.name ?? "")}
        closeLabel={t("close")}
      >
        {editing !== null ? (
          <DiscountForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            discount={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
    </section>
  );
}

function DiscountForm({
  locationId,
  discount,
  onDone,
}: {
  locationId: string;
  discount: Discount | null;
  onDone: () => void;
}) {
  const t = useTranslations("settingsAdmin");
  const tc = useTranslations("common");
  const { currency, symbol } = useLocationMoney();
  const save = useSaveDiscount(locationId);
  const [name, setName] = useState(discount?.name ?? "");
  const [kind, setKind] = useState<DiscountKind>(discount?.kind ?? "percent");
  const [value, setValue] = useState(
    discount
      ? discount.kind === "percent"
        ? bpToPercentText(discount.value)
        : formatMinorForInput(discount.value, currency)
      : "",
  );
  const [appliesTo, setAppliesTo] = useState<Discount["applies_to"]>(discount?.applies_to ?? "check");
  const [requiresApproval, setRequiresApproval] = useState(discount?.requires_approval ?? false);
  const [isActive, setIsActive] = useState(discount?.is_active ?? true);
  const [errors, setErrors] = useState<{ name?: string; value?: string }>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const parsed = kind === "percent" ? percentTextToBp(value) : parseMoneyInput(value, currency);
    const valid = parsed !== null && parsed >= 1 && (kind === "amount" || parsed <= 10_000);
    const next = {
      name: name.trim() ? undefined : t("nameRequired"),
      value: valid ? undefined : t("discountValueInvalid"),
    };
    setErrors(next);
    if (next.name || next.value || parsed === null) return;
    save.mutate(
      {
        id: discount?.id,
        body: {
          name: name.trim(),
          kind,
          value: parsed,
          applies_to: appliesTo,
          requires_approval: requiresApproval,
          is_active: isActive,
        },
      },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("discountSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("name")}
        value={name}
        onChange={(e) => setName(e.target.value)}
        error={errors.name ?? fieldError(save.error, "name")}
      />
      <SelectField
        label={t("discountKind")}
        value={kind}
        onChange={(e) => {
          setKind(e.target.value as DiscountKind);
          setValue("");
        }}
        options={[
          { value: "percent", label: t("kindPercent") },
          { value: "amount", label: t("kindAmount") },
        ]}
      />
      {kind === "percent" ? (
        <Input
          label={t("percentOff")}
          inputMode="decimal"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          error={errors.value ?? fieldError(save.error, "value")}
        />
      ) : (
        <MoneyInput
          label={t("amountOff")}
          symbol={symbol}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          error={errors.value ?? fieldError(save.error, "value")}
        />
      )}
      <SelectField
        label={t("appliesTo")}
        value={appliesTo}
        onChange={(e) => setAppliesTo(e.target.value as Discount["applies_to"])}
        options={[
          { value: "check", label: t("appliesToOptions.check") },
          { value: "item", label: t("appliesToOptions.item") },
        ]}
      />
      <CheckboxField
        label={t("requiresApproval")}
        description={t("requiresApprovalHelp")}
        checked={requiresApproval}
        onChange={(e) => setRequiresApproval(e.target.checked)}
      />
      <CheckboxField label={t("activeField")} checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {discount ? t("save") : t("createDiscount")}
        </Button>
      </div>
    </form>
  );
}
