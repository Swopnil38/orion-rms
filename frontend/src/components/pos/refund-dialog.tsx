"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { useDeviceSetting, useRefund, type Payment } from "@/lib/api/payments";
import { useMoney } from "@/lib/surface";

import { MoneyInput } from "./money-input";
import { usePos } from "./pos-context";
import { ReasonPicker } from "./reason-picker";

/** Refund all or part of a payment, with a reason and manager approval (POS-04). */
export function RefundDialog({
  checkId,
  payment,
  onClose,
}: {
  checkId: string;
  payment: Payment | null;
  onClose: () => void;
}) {
  const t = useTranslations("pos.refund");
  const tc = useTranslations("common");
  return (
    <Dialog
      open={payment !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("title")}
      description={t("description")}
      closeLabel={tc("close")}
    >
      {payment ? <RefundForm key={payment.id} checkId={checkId} payment={payment} onClose={onClose} /> : null}
    </Dialog>
  );
}

function RefundForm({ checkId, payment, onClose }: { checkId: string; payment: Payment; onClose: () => void }) {
  const t = useTranslations("pos.refund");
  const { loc, currency, approve, fail } = usePos();
  const format = useMoney();
  const refund = useRefund(loc, checkId, currency);
  const [drawerId] = useDeviceSetting(loc, "drawer");
  const maxAmount = payment.amount.amount - payment.refunded_amount.amount;
  const maxTip = payment.tip.amount - payment.refunded_tip.amount;
  const [amount, setAmount] = useState<number | null>(maxAmount);
  const [tip, setTip] = useState<number | null>(maxTip);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!reason) return setError(t("pickReason"));
    if ((amount ?? 0) > maxAmount || (tip ?? 0) > maxTip || (amount ?? 0) + (tip ?? 0) <= 0)
      return setError(t("badAmount"));
    setError(null);
    try {
      const done = await approve(
        "payments.refund",
        (token) =>
          refund.mutateAsync({
            paymentId: payment.id,
            amount: amount ?? 0,
            tip: tip ?? 0,
            reason,
            token,
            drawerId: drawerId || null,
          }),
        t("approval", { amount: format({ amount: (amount ?? 0) + (tip ?? 0), currency }) }),
      );
      if (done) {
        toast({ tone: "success", title: t("done") });
        onClose();
      }
    } catch (e) {
      fail(e);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <MoneyInput
        label={t("amount")}
        value={amount}
        onChange={setAmount}
        currency={currency}
        invalidMessage={t("badAmount")}
        helper={t("upTo", { amount: format({ amount: maxAmount, currency }) })}
      />
      {maxTip > 0 ? (
        <MoneyInput
          label={t("tip")}
          value={tip}
          onChange={setTip}
          currency={currency}
          invalidMessage={t("badAmount")}
          helper={t("upTo", { amount: format({ amount: maxTip, currency }) })}
        />
      ) : null}
      <ReasonPicker kind="refund" label={t("reason")} value={reason} onChange={setReason} />
      {error ? (
        <p role="alert" className="text-label text-danger">
          {error}
        </p>
      ) : null}
      <Button variant="danger" size="lg" loading={refund.isPending} onClick={() => void submit()}>
        {t("refund")}
      </Button>
    </div>
  );
}
