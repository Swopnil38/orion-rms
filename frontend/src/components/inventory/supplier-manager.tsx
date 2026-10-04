"use client";

import { PlusIcon, TruckIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { CheckboxGroup } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { MoneyInput } from "@/components/ui/money-input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import { useSaveSupplier, useSuppliers, type Supplier } from "@/lib/api/inventory";
import { formatMinorForInput, parseMoneyInput } from "@/lib/backoffice/decimal";
import { fieldError, useLocationMoney } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

const WEEKDAYS = ["0", "1", "2", "3", "4", "5", "6"] as const;
type Weekday = (typeof WEEKDAYS)[number];

/** INV-04 supplier master: contact, lead time, minimum order and order days. */
export function SupplierManager({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const tm = useTranslations("menuAdmin");
  const canPurchase = useCan("inventory.purchase");
  const suppliers = useSuppliers(locationId);
  const [editing, setEditing] = useState<Supplier | "new" | null>(null);

  const action = canPurchase ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newSupplier")}
    </Button>
  ) : null;

  return (
    <section>
      <SectionToolbar title={t("suppliersTitle")} description={t("suppliersHelp")} actions={action} />
      {suppliers.isPending ? (
        <TableSkeleton />
      ) : suppliers.isError ? (
        <LoadError error={suppliers.error} onRetry={() => void suppliers.refetch()} />
      ) : suppliers.data.length === 0 ? (
        <EmptyState
          icon={<TruckIcon className="size-10" />}
          title={t("suppliersEmptyTitle")}
          body={t("suppliersEmptyBody")}
          action={action}
        />
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th>{t("contact")}</Th>
              <Th numeric>{t("leadTime")}</Th>
              <Th numeric>{t("minimumOrder")}</Th>
              <Th>{t("orderDays")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {suppliers.data.map((s) => (
              <Tr key={s.id}>
                <Td className="font-medium">{s.name}</Td>
                <Td className="text-muted">{[s.contact_name, s.email, s.phone].filter(Boolean).join(" · ") || "—"}</Td>
                <Td numeric>{t("days", { count: s.lead_time_days })}</Td>
                <Td numeric>
                  <MoneyText value={s.minimum_order} />
                </Td>
                <Td className="text-muted">
                  {s.order_days.length ? s.order_days.map((d) => tm(`weekdaysShort.${d}`)).join(", ") : "—"}
                </Td>
                <Td className="text-right">
                  <Button size="sm" variant="ghost" onClick={() => setEditing(s)}>
                    {canPurchase ? t("edit") : t("view")}
                  </Button>
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newSupplier") : (editing?.name ?? "")}
        closeLabel={t("close")}
      >
        {editing !== null ? (
          <SupplierForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            supplier={editing === "new" ? null : editing}
            canEdit={canPurchase}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
    </section>
  );
}

function SupplierForm({
  locationId,
  supplier,
  canEdit,
  onDone,
}: {
  locationId: string;
  supplier: Supplier | null;
  canEdit: boolean;
  onDone: () => void;
}) {
  const t = useTranslations("inventoryAdmin");
  const tm = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const { currency, symbol } = useLocationMoney();
  const save = useSaveSupplier(locationId);
  const [name, setName] = useState(supplier?.name ?? "");
  const [contact, setContact] = useState(supplier?.contact_name ?? "");
  const [email, setEmail] = useState(supplier?.email ?? "");
  const [phone, setPhone] = useState(supplier?.phone ?? "");
  const [lead, setLead] = useState(String(supplier?.lead_time_days ?? 1));
  const [minimum, setMinimum] = useState(formatMinorForInput(supplier?.minimum_order.amount ?? 0, currency));
  const [days, setDays] = useState<Weekday[]>((supplier?.order_days ?? []).map((d) => String(d) as Weekday));
  const [notes, setNotes] = useState(supplier?.notes ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (!name.trim()) next.name = t("nameRequired");
    if (email.trim() && !/^\S+@\S+\.\S+$/.test(email.trim())) next.email = t("emailInvalid");
    if (!/^\d+$/.test(lead.trim()) || Number(lead) > 60) next.lead = t("leadInvalid");
    const minimumMinor = parseMoneyInput(minimum, currency);
    if (minimumMinor === null) next.minimum = t("moneyInvalid");
    setErrors(next);
    if (Object.keys(next).length || minimumMinor === null) return;
    save.mutate(
      {
        id: supplier?.id,
        body: {
          name: name.trim(),
          contact_name: contact.trim(),
          email: email.trim(),
          phone: phone.trim(),
          lead_time_days: Number(lead),
          minimum_order: { amount: minimumMinor, currency },
          order_days: days.map(Number).sort(),
          notes: notes.trim(),
        },
      },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("supplierSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <fieldset disabled={!canEdit} className="flex flex-col gap-4">
        <Input
          label={t("name")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          error={errors.name ?? fieldError(save.error, "name")}
        />
        <Input label={t("contactName")} value={contact} onChange={(e) => setContact(e.target.value)} />
        <Input
          label={t("email")}
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          helper={t("emailHelp")}
          error={errors.email ?? fieldError(save.error, "email")}
        />
        <Input label={t("phone")} type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
        <div className="grid grid-cols-2 gap-3">
          <Input
            label={t("leadTimeDays")}
            inputMode="numeric"
            value={lead}
            onChange={(e) => setLead(e.target.value)}
            error={errors.lead}
          />
          <MoneyInput
            label={t("minimumOrder")}
            symbol={symbol}
            value={minimum}
            onChange={(e) => setMinimum(e.target.value)}
            error={errors.minimum}
          />
        </div>
        <CheckboxGroup
          legend={t("orderDays")}
          options={WEEKDAYS.map((d) => ({ value: d, label: tm(`weekdays.${d}`) }))}
          value={days}
          onChange={setDays}
          disabled={!canEdit}
        />
        <TextareaField label={t("notes")} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </fieldset>
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      {canEdit ? (
        <div className="flex justify-end gap-2">
          <Button onClick={onDone}>{tc("cancel")}</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            {supplier ? t("saveSupplier") : t("createSupplier")}
          </Button>
        </div>
      ) : null}
    </form>
  );
}
