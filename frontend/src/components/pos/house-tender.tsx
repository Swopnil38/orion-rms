"use client";

import { BankIcon, WifiSlashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { chargeCap } from "@/components/house/house-math";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/select-field";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { newClientId, useHouseAccounts, useHouseCharge } from "@/lib/api/house";
import { useMoney } from "@/lib/surface";

import { usePos } from "./pos-context";

/**
 * Tender: charge (part of) the check to a house account (POS-04). Anyone who takes payments can
 * pick an account; without the house-charge permission the server asks for a manager's PIN. The
 * credit limit is enforced by the server, so an over-limit charge is refused with the room left.
 */
export function HouseTender({
  checkId,
  amount,
  tip,
  seat,
  due,
  disabled,
  onCharged,
}: {
  checkId: string;
  amount: number;
  tip: number;
  seat: number | null;
  due: number;
  disabled: boolean;
  onCharged: () => void;
}) {
  const t = useTranslations("posHouse");
  const tc = useTranslations("common");
  const { loc, currency, online, approve, fail } = usePos();
  const format = useMoney();
  const accounts = useHouseAccounts(loc, online);
  const charge = useHouseCharge(loc, checkId, currency);
  const [accountId, setAccountId] = useState("");
  // One id per attempt, kept across the manager-approval retry so a replay returns the same payment.
  const attempt = useRef(newClientId());

  const active = (accounts.data ?? []).filter((a) => a.is_active);
  const account = active.find((a) => a.id === accountId);
  const total = amount + tip;
  const cap = chargeCap(total, account);
  const overLimit = account !== undefined && account.available_credit !== null && total > cap;

  if (!online) {
    return (
      <p className="flex items-center gap-2 rounded-md bg-warning-bg p-3 text-warning">
        <WifiSlashIcon aria-hidden weight="bold" className="size-5" />
        {t("offline")}
      </p>
    );
  }
  if (accounts.isPending) return <Spinner label={tc("loading")} />;
  if (accounts.isError)
    return (
      <p role="alert" className="rounded-md bg-danger-bg p-3 text-danger">
        {accounts.error instanceof ApiError ? accounts.error.message : tc("errorGeneric")}
      </p>
    );
  if (active.length === 0) return <p className="text-muted">{t("none")}</p>;

  const run = async () => {
    if (!account) return;
    const clientId = attempt.current;
    try {
      const done = await approve(
        "payments.house_charge",
        (token) => charge.mutateAsync({ accountId: account.id, amount, tip, seat, token, clientId }),
        t("approval", { account: account.name, amount: format({ amount: total, currency }) }),
      );
      if (done) {
        attempt.current = newClientId();
        toast({
          tone: "success",
          title: t("charged", { amount: format({ amount: total, currency }), account: account.name }),
        });
        onCharged();
      }
    } catch (e) {
      if (e instanceof ApiError && e.code === "credit_limit_exceeded") {
        const left = Number(e.fields.available_credit?.[0] ?? 0);
        toast({
          tone: "error",
          title: t("overLimit"),
          description: Number.isFinite(left)
            ? t("roomLeft", { amount: format({ amount: left, currency }) })
            : undefined,
        });
        // The attempt did not create a payment, so a different amount is a new attempt.
        attempt.current = newClientId();
        return;
      }
      fail(e);
    }
  };

  return (
    <div className="flex max-w-md flex-col gap-3">
      <SelectField
        label={t("account")}
        placeholder={t("chooseAccount")}
        value={accountId}
        onChange={(e) => {
          setAccountId(e.target.value);
          attempt.current = newClientId();
        }}
        options={active.map((a) => ({ value: a.id, label: a.name }))}
        helper={account?.available_credit ? t("available", { amount: format(account.available_credit) }) : undefined}
        error={overLimit ? t("overLimitInline", { amount: format({ amount: cap, currency }) }) : undefined}
      />
      <Button
        variant="primary"
        size="xl"
        disabled={disabled || !account || total <= 0 || due <= 0 || overLimit}
        loading={charge.isPending}
        icon={<BankIcon aria-hidden weight="bold" className="size-6" />}
        onClick={() => void run()}
      >
        {t("charge", { amount: format({ amount: total, currency }) })}
      </Button>
    </div>
  );
}
