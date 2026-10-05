"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { MoneyInput, parseMoneyInput } from "@/components/staff/money-input";
import { FormLevelError, fieldError } from "@/components/staff/query-state";
import { SelectField } from "@/components/staff/select-field";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { toast } from "@/components/ui/toast";
import { formatMinorForInput } from "@/lib/backoffice/decimal";
import {
  SETTLEMENT_METHODS,
  newClientId,
  useRecordHousePayment,
  type HouseAccount,
  type SettlementMethod,
} from "@/lib/api/house";
import { useMoney, useSurface } from "@/lib/surface";

import { settlementError } from "./house-math";

/** The customer pays down what they owe (POS-04). Cannot go below zero; not a sale. */
export function RecordPaymentDialog({
  account,
  open,
  onClose,
}: {
  account: HouseAccount;
  open: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("houseAccounts");
  const tc = useTranslations("common");
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={t("recordPaymentTitle", { name: account.name })}
      description={t("recordPaymentHelp")}
      closeLabel={tc("close")}
    >
      {open ? <PaymentForm account={account} onClose={onClose} /> : null}
    </Dialog>
  );
}

function PaymentForm({ account, onClose }: { account: HouseAccount; onClose: () => void }) {
  const t = useTranslations("houseAccounts");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const money = useMoney();
  const record = useRecordHousePayment(location.id, location.currency);
  const balance = account.balance?.amount ?? 0;
  // One id per opening of the form: a retry after a lost response is applied once.
  const [clientId] = useState(newClientId);
  const [amount, setAmount] = useState(formatMinorForInput(balance, location.currency));
  const [method, setMethod] = useState<SettlementMethod>("check");
  const [reference, setReference] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const parsed = parseMoneyInput(amount, location.currency);
    const problem = settlementError(parsed, balance);
    if (problem !== null || parsed === null) {
      setError(problem === "tooMuch" ? t("tooMuch", { balance: money(account.balance) }) : t("amountInvalid"));
      return;
    }
    setError(null);
    record.mutate(
      { accountId: account.id, amount: parsed, method, reference: reference.trim(), clientId },
      {
        onSuccess: () => {
          toast({ tone: "success", title: t("paymentRecorded", { name: account.name }) });
          onClose();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <p className="text-body">{t("owes", { balance: money(account.balance) })}</p>
      <MoneyInput
        label={t("amount")}
        currency={location.currency}
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
        error={error ?? fieldError(record.error, "amount")}
      />
      <SelectField
        label={t("method")}
        value={method}
        onChange={(e) => setMethod(e.target.value as SettlementMethod)}
        options={SETTLEMENT_METHODS.map((m) => ({ value: m, label: t(`methods.${m as "cash"}`) }))}
        error={fieldError(record.error, "method")}
      />
      <Input
        label={t("reference")}
        helper={t("referenceHelp")}
        value={reference}
        maxLength={80}
        onChange={(e) => setReference(e.target.value)}
      />
      <FormLevelError error={record.error} shownFields={["amount", "method"]} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onClose} disabled={record.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={record.isPending}>
          {t("recordPayment")}
        </Button>
      </div>
    </form>
  );
}
