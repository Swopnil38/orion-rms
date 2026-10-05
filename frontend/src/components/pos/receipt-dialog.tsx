"use client";

import { EnvelopeSimpleIcon, PrinterIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { useEmailReceipt, useReceipt, type Receipt } from "@/lib/api/payments";
import { ApiError } from "@/lib/api/client";
import { useSurface } from "@/lib/surface";

import { usePos } from "./pos-context";

/**
 * Receipt (POS-07): the server's structured receipt, browser print, and email. ESC/POS printers
 * on the local network are reached through the printer's HTTP API (Architecture §8); until a
 * printer driver is configured, Print uses the browser's print dialog as the documented fallback.
 */
export function ReceiptDialog({ open, checkId, onClose }: { open: boolean; checkId: string; onClose: () => void }) {
  const t = useTranslations("pos.receipt");
  const tc = useTranslations("common");
  const { loc, online, fail } = usePos();
  const receipt = useReceipt(loc, checkId, open && online);
  const email = useEmailReceipt(loc, checkId);
  const [address, setAddress] = useState("");
  const fieldError = email.error instanceof ApiError ? email.error.fields.email?.[0] : undefined;

  const send = (e: FormEvent) => {
    e.preventDefault();
    email.mutate(address.trim(), {
      onSuccess: () => toast({ tone: "success", title: t("emailed") }),
      onError: (error) => {
        if (!(error instanceof ApiError && error.fields.email)) fail(error);
      },
    });
  };

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()} title={t("title")} closeLabel={tc("close")}>
      {!online ? (
        <p className="text-muted">{t("offline")}</p>
      ) : receipt.isPending ? (
        <div className="flex justify-center p-6">
          <Spinner label={tc("loading")} className="size-8" />
        </div>
      ) : receipt.isError ? (
        <div className="flex flex-col items-start gap-3">
          <p role="alert" className="text-danger">
            {t("loadError")}
          </p>
          <Button onClick={() => void receipt.refetch()}>{tc("retry")}</Button>
        </div>
      ) : (
        <div className="flex max-h-[60dvh] flex-col gap-4 overflow-y-auto">
          <ReceiptView receipt={receipt.data} />
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              icon={<PrinterIcon aria-hidden weight="bold" className="size-5" />}
              onClick={() => window.print()}
            >
              {t("print")}
            </Button>
          </div>
          <form onSubmit={send} className="flex items-end gap-2">
            <div className="flex-1">
              <Input
                type="email"
                label={t("email")}
                value={address}
                autoComplete="off"
                onChange={(e) => setAddress(e.target.value)}
                helper={t("emailHelp")}
                error={fieldError}
              />
            </div>
            <Button
              type="submit"
              loading={email.isPending}
              icon={<EnvelopeSimpleIcon aria-hidden weight="bold" className="size-5" />}
            >
              {t("send")}
            </Button>
          </form>
        </div>
      )}
    </Dialog>
  );
}

/** Structured receipt; the only part of the page that prints (see the print style below). */
export function ReceiptView({ receipt }: { receipt: Receipt }) {
  const t = useTranslations("pos.receipt");
  const format = useFormatter();
  const { location } = useSurface();
  const neg = (m: Receipt["total"]) => ({ ...m, amount: -m.amount });
  return (
    <div className="pos-receipt rounded-md border border-border bg-surface p-4 font-mono text-label">
      {/* Print only the receipt: everything else on the page is hidden while printing. */}
      <style>{`@media print { body * { visibility: hidden !important; } .pos-receipt, .pos-receipt * { visibility: visible !important; } .pos-receipt { position: absolute; inset: 0; border: 0; } }`}</style>
      <p className="text-center font-semibold">{receipt.location_name}</p>
      <p className="text-center">
        {t("header", { number: receipt.number, table: receipt.table || "—", server: receipt.server })}
      </p>
      <p className="mb-3 text-center">
        {format.dateTime(new Date(receipt.closed_at ?? receipt.opened_at), {
          dateStyle: "medium",
          timeStyle: "short",
          timeZone: location.timezone,
        })}
      </p>
      <ul className="flex flex-col gap-1 border-y border-dashed border-border-strong py-2">
        {receipt.lines.map((line, i) => (
          <li key={i}>
            <div className="flex justify-between gap-2">
              <span>{t("line", { qty: line.quantity, name: line.name })}</span>
              <MoneyText value={line.amount} />
            </div>
            {line.modifiers.length ? <div className="pl-4 text-muted">{line.modifiers.join(", ")}</div> : null}
            {line.comp ? <div className="pl-4 text-muted">{t("comp")}</div> : null}
          </li>
        ))}
      </ul>
      <dl className="flex flex-col gap-1 py-2">
        {receipt.discounts.map((d, i) => (
          <Row key={i} label={d.name} value={neg(d.amount)} />
        ))}
        <Row label={t("subtotal")} value={receipt.subtotal} />
        {receipt.service_charge_total.amount ? (
          <Row label={t("serviceCharge")} value={receipt.service_charge_total} />
        ) : null}
        <Row label={receipt.prices_include_tax ? t("taxIncluded") : t("tax")} value={receipt.tax_total} />
        <Row label={t("total")} value={receipt.total} strong />
        {receipt.tip_total.amount ? <Row label={t("tip")} value={receipt.tip_total} /> : null}
      </dl>
      {receipt.payments.length ? (
        <dl className="flex flex-col gap-1 border-t border-dashed border-border-strong pt-2">
          {receipt.payments.map((p, i) => (
            <Row
              key={i}
              label={p.tender === "card" ? t("paidCard", { card: p.card || t("card") }) : t("paidCash")}
              value={{ ...p.amount, amount: p.amount.amount + p.tip.amount }}
            />
          ))}
          {receipt.payments.some((p) => p.change.amount) ? (
            <Row
              label={t("change")}
              value={{ ...receipt.total, amount: receipt.payments.reduce((s, p) => s + p.change.amount, 0) }}
            />
          ) : null}
          {receipt.balance_due.amount ? <Row label={t("balance")} value={receipt.balance_due} strong /> : null}
        </dl>
      ) : null}
      <p className="mt-3 text-center">{t("thanks")}</p>
    </div>
  );
}

function Row({ label, value, strong = false }: { label: string; value: Receipt["total"]; strong?: boolean }) {
  return (
    <div className={strong ? "flex justify-between gap-2 font-semibold" : "flex justify-between gap-2"}>
      <dt>{label}</dt>
      <dd>
        <MoneyText value={value} />
      </dd>
    </div>
  );
}
