"use client";

import { CheckCircleIcon, ReceiptIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useRef, useState, type FormEvent } from "react";

import { ChoiceChips, Stepper } from "@/components/pos/stepper";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/client";
import {
  useConfirmGuestPayment,
  useEmailGuestReceipt,
  useGuestReceipt,
  usePublicTableCheck,
  useStartGuestPayment,
  type GuestCheck,
  type GuestPayment,
} from "@/lib/api/public";
import { uuid7 } from "@/lib/ids";
import {
  MAX_WAYS,
  MIN_WAYS,
  chargeTotal,
  paymentAmount,
  percentLabel,
  tipForShare,
  type PayChoice,
} from "@/lib/public/pay";

import { PaymentBox } from "./payment-box";
import { PublicQuery, useFormatMinor } from "./public-page";

/** The table's bill (FOH-06): items so far, totals, and pay all of it or an even share. */
export function TableCheckView({ token, paymentEnabled }: { token: string; paymentEnabled: boolean }) {
  const query = usePublicTableCheck(token);
  const t = useTranslations("guestTable.check");
  // Kept above the check so the receipt survives the check closing once it is paid in full.
  const [paidId, setPaidId] = useState<string | null>(null);
  return (
    <PublicQuery query={query}>
      {(body) =>
        paidId ? (
          <ReceiptView token={token} paymentId={paidId} currency={body.currency} onDone={() => setPaidId(null)} />
        ) : body.check ? (
          <CheckBody
            token={token}
            check={body.check}
            currency={body.currency}
            paymentEnabled={paymentEnabled}
            onPaid={setPaidId}
          />
        ) : (
          <EmptyState icon={<ReceiptIcon className="size-10" />} title={t("noneTitle")} body={t("noneBody")} />
        )
      }
    </PublicQuery>
  );
}

function CheckBody({
  token,
  check,
  currency,
  paymentEnabled,
  onPaid,
}: {
  token: string;
  check: GuestCheck;
  currency: string;
  paymentEnabled: boolean;
  onPaid: (paymentId: string) => void;
}) {
  const t = useTranslations("guestTable.check");
  const money = useFormatMinor(currency);

  const due = check.payable_now.amount;
  return (
    <div className="flex flex-col gap-4">
      <Card className="flex flex-col gap-3 p-4">
        <h2 className="text-h3 font-semibold">{t("title", { number: check.number })}</h2>
        <ul className="flex flex-col gap-2">
          {check.items.map((item) => (
            <li key={item.id} className="flex items-start justify-between gap-3">
              <div className="flex flex-col">
                <span className="text-body">
                  {item.quantity} × {item.name}
                </span>
                {item.modifiers.length > 0 ? (
                  <span className="text-caption text-muted">{item.modifiers.join(", ")}</span>
                ) : null}
              </div>
              <span className="tabular text-body">{money(item.line_total.amount)}</span>
            </li>
          ))}
        </ul>
        <dl className="flex flex-col gap-1 border-t border-border pt-3 text-body">
          <Row label={t("subtotal")} value={money(check.subtotal.amount)} />
          {check.discount_total.amount !== 0 ? (
            <Row label={t("discounts")} value={money(-Math.abs(check.discount_total.amount))} />
          ) : null}
          {check.service_charge_total.amount !== 0 ? (
            <Row label={t("service")} value={money(check.service_charge_total.amount)} />
          ) : null}
          <Row label={t("tax")} value={money(check.tax_total.amount)} />
          <Row label={t("total")} value={money(check.total.amount)} strong />
          {check.paid_total.amount > 0 ? <Row label={t("paid")} value={money(check.paid_total.amount)} /> : null}
          <Row label={t("balance")} value={money(check.balance_due.amount)} strong />
        </dl>
      </Card>

      {check.awaiting_confirmation ? (
        <p role="status" className="rounded-md bg-warning-bg p-3 text-label text-warning">
          {t("awaiting")}
        </p>
      ) : null}

      {!paymentEnabled ? (
        <p className="text-label text-muted">{t("payWithServer")}</p>
      ) : due <= 0 ? (
        check.balance_due.amount <= 0 ? (
          <Badge
            tone="success"
            className="self-start"
            icon={<CheckCircleIcon aria-hidden weight="fill" className="size-4" />}
          >
            {t("settled")}
          </Badge>
        ) : (
          <p role="status" className="text-label text-muted">
            {t("paymentInProgress")}
          </p>
        )
      ) : (
        <PayPanel token={token} check={check} currency={currency} due={due} onPaid={onPaid} />
      )}
    </div>
  );
}

function Row({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={`flex justify-between gap-3 ${strong ? "font-semibold" : "text-muted"}`}>
      <dt>{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}

function PayPanel({
  token,
  check,
  currency,
  due,
  onPaid,
}: {
  token: string;
  check: GuestCheck;
  currency: string;
  due: number;
  onPaid: (paymentId: string) => void;
}) {
  const t = useTranslations("guestTable.pay");
  const tc = useTranslations("common");
  const money = useFormatMinor(currency);
  const [choice, setChoice] = useState<PayChoice>({ mode: "all", ways: 2, tipIndex: null });
  const [started, setStarted] = useState<GuestPayment | null>(null);
  const start = useStartGuestPayment(token);
  const confirm = useConfirmGuestPayment(token);
  const attempt = useRef<{ sig: string; id: string } | null>(null);

  const amount = paymentAmount(due, choice);
  const tipOption = choice.tipIndex === null ? null : (check.tip_options[choice.tipIndex] ?? null);
  const tip = tipOption ? tipForShare(tipOption.amount.amount, amount, due) : 0;

  const begin = (event: FormEvent) => {
    event.preventDefault();
    const sig = `${choice.mode}:${choice.ways}:${amount}:${tip}`;
    // One id per distinct payment, so a retried tap resumes the same payment instead of charging twice.
    if (attempt.current?.sig !== sig) attempt.current = { sig, id: uuid7() };
    start.mutate(
      {
        client_id: attempt.current.id,
        tip: { amount: tip, currency },
        ...(choice.mode === "split" ? { ways: choice.ways } : { amount: { amount, currency } }),
      },
      { onSuccess: setStarted },
    );
  };

  const finish = async (payment: GuestPayment): Promise<string | void> => {
    const result = await confirm.mutateAsync(payment.payment_id);
    if (result.status === "succeeded") {
      onPaid(result.payment_id);
      return;
    }
    if (result.status === "failed" || result.status === "canceled") {
      attempt.current = null;
      setStarted(null);
      return result.failure_message || t("declined");
    }
    return t("notFinished");
  };

  if (started) {
    return (
      <Card className="flex flex-col gap-3 p-4">
        <PaymentBox
          clientSecret={started.client_secret}
          publishableKey={started.publishable_key}
          amountLabel={money(chargeTotal(started.amount.amount, started.tip.amount))}
          payLabel={t("payNow", { amount: money(chargeTotal(started.amount.amount, started.tip.amount)) })}
          onPaid={() => finish(started)}
        />
        <Button onClick={() => setStarted(null)}>{t("changeAmount")}</Button>
      </Card>
    );
  }

  return (
    <form onSubmit={begin} className="flex flex-col gap-4">
      <Card className="flex flex-col gap-4 p-4">
        <h2 className="text-h3 font-semibold">{t("title")}</h2>
        <ChoiceChips
          label={t("how")}
          value={choice.mode}
          onChange={(mode) => setChoice((c) => ({ ...c, mode }))}
          options={[
            { value: "all" as const, label: t("all", { amount: money(due) }) },
            { value: "split" as const, label: t("split") },
          ]}
        />
        {choice.mode === "split" ? (
          <div className="flex flex-col gap-2">
            <Stepper
              label={t("ways")}
              value={choice.ways}
              min={MIN_WAYS}
              max={MAX_WAYS}
              onChange={(ways) => setChoice((c) => ({ ...c, ways }))}
              decreaseLabel={t("fewerWays")}
              increaseLabel={t("moreWays")}
            />
            <p role="status" className="text-label text-muted">
              {t("yourShare", { amount: money(amount) })}
            </p>
          </div>
        ) : null}
        {check.tip_options.length > 0 ? (
          <ChoiceChips
            label={t("tip")}
            value={choice.tipIndex ?? -1}
            onChange={(i) => setChoice((c) => ({ ...c, tipIndex: i < 0 ? null : i }))}
            options={[
              { value: -1, label: t("noTip") },
              ...check.tip_options.map((o, i) => ({ value: i, label: percentLabel(o.percent_bp) })),
            ]}
          />
        ) : null}
        <div className="flex items-baseline justify-between border-t border-border pt-3">
          <span className="text-body-touch font-semibold">{t("youPay")}</span>
          <span className="tabular text-h3 font-semibold">{money(chargeTotal(amount, tip))}</span>
        </div>
        {start.isError ? (
          <p role="alert" className="rounded-md bg-danger-bg p-3 text-label text-danger">
            {start.error instanceof ApiError ? start.error.message : tc("errorGeneric")}
          </p>
        ) : null}
        <Button type="submit" variant="primary" size="lg" fullWidth loading={start.isPending} disabled={amount <= 0}>
          {t("continue", { amount: money(chargeTotal(amount, tip)) })}
        </Button>
      </Card>
    </form>
  );
}

/** Thank-you, the receipt for what was just paid, and an email option. */
function ReceiptView({
  token,
  paymentId,
  currency,
  onDone,
}: {
  token: string;
  paymentId: string;
  currency: string;
  onDone: () => void;
}) {
  const t = useTranslations("guestTable.receipt");
  const query = useGuestReceipt(token, paymentId);
  const money = useFormatMinor(currency);
  const email = useEmailGuestReceipt(token, paymentId);
  const [address, setAddress] = useState("");

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <CheckCircleIcon aria-hidden weight="fill" className="size-10 shrink-0 text-success" />
        <h2 className="text-h2 font-bold">{t("thanks")}</h2>
      </div>
      <PublicQuery query={query}>
        {(r) => (
          <Card className="flex flex-col gap-3 p-4">
            <p className="text-label text-muted">
              {t("meta", { place: r.location_name, table: r.table, number: r.number })}
            </p>
            <ul className="flex flex-col gap-1">
              {r.lines.map((line, i) => (
                <li key={i} className="flex justify-between gap-3 text-body">
                  <span>
                    {line.quantity} × {line.name}
                    {line.comp ? ` (${t("comp")})` : ""}
                  </span>
                  <span className="tabular">{money(line.amount.amount)}</span>
                </li>
              ))}
            </ul>
            <dl className="flex flex-col gap-1 border-t border-border pt-3">
              <Row label={t("total")} value={money(r.total.amount)} />
              <Row label={t("paidNow")} value={money(r.paid.amount)} strong />
              {r.tip.amount > 0 ? <Row label={t("tip")} value={money(r.tip.amount)} /> : null}
              {r.balance_due.amount > 0 ? <Row label={t("stillDue")} value={money(r.balance_due.amount)} /> : null}
            </dl>
          </Card>
        )}
      </PublicQuery>
      {query.data && query.data.balance_due.amount > 0 ? (
        <div className="flex flex-col gap-2">
          <p className="text-label text-muted">{t("moreDue")}</p>
          <Button onClick={onDone}>{t("backToBill")}</Button>
        </div>
      ) : null}
      {email.isSuccess ? (
        <p role="status" className="rounded-md bg-success-bg p-3 text-label text-success">
          {t("emailSent")}
        </p>
      ) : (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            email.mutate(address.trim());
          }}
        >
          <Input
            label={t("emailLabel")}
            type="email"
            autoComplete="email"
            required
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            error={email.error instanceof ApiError ? (email.error.fields.email?.[0] ?? email.error.message) : undefined}
          />
          <Button type="submit" loading={email.isPending} disabled={!address.trim()}>
            {t("emailSend")}
          </Button>
        </form>
      )}
    </div>
  );
}
