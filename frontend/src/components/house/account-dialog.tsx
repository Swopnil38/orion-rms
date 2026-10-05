"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { MoneyInput, parseMoneyInput } from "@/components/staff/money-input";
import { FormLevelError, fieldError } from "@/components/staff/query-state";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { toast } from "@/components/ui/toast";
import { formatMinorForInput } from "@/lib/backoffice/decimal";
import { useSaveHouseAccount, type HouseAccount } from "@/lib/api/house";
import { useSurface } from "@/lib/surface";

/** Create or edit an account, including its credit limit (POS-04). */
export function AccountDialog({
  account,
  open,
  onClose,
}: {
  account: HouseAccount | null;
  open: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("houseAccounts");
  const tc = useTranslations("common");
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={account ? t("editTitle") : t("newTitle")}
      description={t("formHelp")}
      closeLabel={tc("close")}
    >
      {open ? <AccountForm key={account?.id ?? "new"} account={account} onClose={onClose} /> : null}
    </Dialog>
  );
}

const FIELDS = ["name", "contact_name", "email", "phone", "credit_limit", "notes", "is_active"] as const;

function AccountForm({ account, onClose }: { account: HouseAccount | null; onClose: () => void }) {
  const t = useTranslations("houseAccounts");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const save = useSaveHouseAccount(location.id);
  const [values, setValues] = useState({
    name: account?.name ?? "",
    contact_name: account?.contact_name ?? "",
    email: account?.email ?? "",
    phone: account?.phone ?? "",
    limit: account?.credit_limit ? formatMinorForInput(account.credit_limit.amount, location.currency) : "",
    notes: account?.notes ?? "",
    is_active: account?.is_active ?? true,
  });
  const [errors, setErrors] = useState<{ name?: string; limit?: string }>({});
  const set = (key: keyof typeof values) => (value: string | boolean) => setValues((v) => ({ ...v, [key]: value }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const limit = values.limit.trim() === "" ? 0 : parseMoneyInput(values.limit, location.currency);
    const next: typeof errors = {};
    if (!values.name.trim()) next.name = t("nameRequired");
    if (limit === null) next.limit = t("limitInvalid");
    setErrors(next);
    if (next.name || next.limit || limit === null) return;
    save.mutate(
      {
        id: account?.id,
        body: {
          name: values.name.trim(),
          contact_name: values.contact_name.trim(),
          email: values.email.trim(),
          phone: values.phone.trim(),
          credit_limit: { amount: limit, currency: location.currency },
          notes: values.notes.trim(),
          is_active: values.is_active,
        },
      },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("saved", { name: saved.name }) });
          onClose();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("name")}
        value={values.name}
        onChange={(e) => set("name")(e.target.value)}
        error={errors.name ?? fieldError(save.error, "name")}
      />
      <MoneyInput
        label={t("creditLimit")}
        currency={location.currency}
        value={values.limit}
        onChange={(e) => set("limit")(e.target.value)}
        helper={t("limitHelp")}
        error={errors.limit ?? fieldError(save.error, "credit_limit")}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <Input label={t("contact")} value={values.contact_name} onChange={(e) => set("contact_name")(e.target.value)} />
        <Input
          label={t("phone")}
          type="tel"
          value={values.phone}
          onChange={(e) => set("phone")(e.target.value)}
          error={fieldError(save.error, "phone")}
        />
      </div>
      <Input
        label={t("email")}
        type="email"
        value={values.email}
        onChange={(e) => set("email")(e.target.value)}
        error={fieldError(save.error, "email")}
      />
      <Input label={t("notes")} value={values.notes} maxLength={200} onChange={(e) => set("notes")(e.target.value)} />
      {account ? (
        <label className="flex items-center gap-2 text-body">
          <input
            type="checkbox"
            className="size-4"
            checked={values.is_active}
            onChange={(e) => set("is_active")(e.target.checked)}
          />
          {t("isActive")}
          <span className="text-caption text-muted">{t("isActiveHelp")}</span>
        </label>
      ) : null}
      <FormLevelError error={save.error} shownFields={FIELDS} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onClose} disabled={save.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {account ? t("save") : t("create")}
        </Button>
      </div>
    </form>
  );
}
