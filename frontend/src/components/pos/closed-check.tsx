"use client";

import { ArrowCounterClockwiseIcon, ArrowLeftIcon, ReceiptIcon, SealCheckIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PrintButton } from "@/components/printing/print-button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { useCheckMutations, type Check } from "@/lib/api/orders";
import { useCheckPayments } from "@/lib/api/payments";

import { PaymentsList } from "./payment-panel";
import { useCheckTitle, usePos } from "./pos-context";
import { ReceiptDialog } from "./receipt-dialog";

/** A closed (or voided) check: receipt, refunds and reopen with manager approval (POS-04, POS-07). */
export function ClosedCheck({ check, onBack }: { check: Check; onBack: () => void }) {
  const t = useTranslations("pos.closed");
  const tc = useTranslations("common");
  const { loc, online, approve, fail } = usePos();
  const title = useCheckTitle();
  const payments = useCheckPayments(loc, check.id, online && check.number > 0);
  const { action } = useCheckMutations(loc, check.id);
  const [receipt, setReceipt] = useState(false);
  const [reopening, setReopening] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const voided = check.status === "voided";

  const reopen = async () => {
    if (!reason.trim()) return setError(t("reasonRequired"));
    try {
      const done = await approve(
        "orders.reopen",
        (token) => action.mutateAsync({ action: "reopen", reason: reason.trim(), token }),
        t("reopenApproval", { title: title(check) }),
      );
      if (done) setReopening(false);
    } catch (e) {
      fail(e);
    }
  };

  return (
    <div className="flex flex-1 justify-center overflow-y-auto p-6">
      <div className="flex w-full max-w-2xl flex-col gap-6">
        <Button
          variant="ghost"
          className="self-start"
          icon={<ArrowLeftIcon aria-hidden weight="bold" className="size-5" />}
          onClick={onBack}
        >
          {t("backToTables")}
        </Button>
        <Card className="flex flex-col gap-4">
          <div className="flex items-center gap-3">
            <SealCheckIcon aria-hidden weight="bold" className="size-8 text-success" />
            <div className="flex-1">
              <h1 className="text-h1 font-bold">{title(check)}</h1>
              <p className="text-muted">
                {voided
                  ? t("voided")
                  : check.mode === "counter" && check.number
                    ? t("orderReady", { number: check.number })
                    : t("closed")}
              </p>
            </div>
            <Badge tone={voided ? "danger" : "success"}>{voided ? t("voidedBadge") : t("closedBadge")}</Badge>
          </div>
          <dl className="grid grid-cols-3 gap-4">
            <div>
              <dt className="text-label text-muted">{t("total")}</dt>
              <dd>
                <MoneyText value={check.total} className="text-h2 font-semibold" />
              </dd>
            </div>
            <div>
              <dt className="text-label text-muted">{t("tips")}</dt>
              <dd>
                <MoneyText value={check.tip_total} className="text-h2 font-semibold" />
              </dd>
            </div>
            <div>
              <dt className="text-label text-muted">{t("covers")}</dt>
              <dd className="tabular text-h2 font-semibold">{check.covers}</dd>
            </div>
          </dl>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="lg"
              disabled={!online}
              icon={<ReceiptIcon aria-hidden weight="bold" className="size-5" />}
              onClick={() => setReceipt(true)}
            >
              {t("receipt")}
            </Button>
            {!voided && check.number > 0 ? (
              <PrintButton
                locationId={loc}
                kind="receipt"
                documentId={check.id}
                queueLabel={t("printReceiptLabel", { number: check.number })}
                size="lg"
              />
            ) : null}
            {!voided ? (
              <Button
                size="lg"
                disabled={!online}
                icon={<ArrowCounterClockwiseIcon aria-hidden weight="bold" className="size-5" />}
                onClick={() => setReopening(true)}
              >
                {t("reopen")}
              </Button>
            ) : null}
            <Button size="lg" onClick={onBack}>
              {t("done")}
            </Button>
          </div>
          {!online ? <p className="text-caption text-muted">{t("offline")}</p> : null}
        </Card>
        <PaymentsList check={check} overlaid={null} payments={payments.data?.payments ?? []} />
      </div>
      <ReceiptDialog open={receipt} checkId={check.id} onClose={() => setReceipt(false)} />
      <Dialog
        open={reopening}
        onOpenChange={setReopening}
        title={t("reopenTitle", { title: title(check) })}
        description={t("reopenBody")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setReopening(false)}>{tc("cancel")}</Button>
            <Button variant="primary" loading={action.isPending} onClick={() => void reopen()}>
              {t("reopen")}
            </Button>
          </>
        }
      >
        <Input
          label={t("reason")}
          value={reason}
          maxLength={200}
          error={error ?? undefined}
          onChange={(e) => setReason(e.target.value)}
        />
      </Dialog>
    </div>
  );
}
