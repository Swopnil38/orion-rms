"use client";

import {
  ArrowLeftIcon,
  CreditCardIcon,
  MoneyIcon,
  SealCheckIcon,
  WarningOctagonIcon,
  WifiSlashIcon,
} from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import type { Check } from "@/lib/api/orders";
import {
  useCancelPayment,
  useCardPayment,
  useCheckPayments,
  useDeviceSetting,
  useDrawerSessions,
  useSplit,
  type Payment,
} from "@/lib/api/payments";
import type { OverlaidCheck } from "@/lib/api/pos-offline";
import { useCan, useMoney } from "@/lib/surface";

import { HouseTender } from "./house-tender";
import { MoneyInput } from "./money-input";
import { usePos } from "./pos-context";
import { RefundDialog } from "./refund-dialog";
import { divRoundHalfUp } from "./pricing";
import { ChoiceChips, Stepper } from "./stepper";

type SplitMode = "full" | "even" | "seat" | "items";
type TipChoice = "none" | "custom" | number;

/** Cash quick-tender: exact, then the next round bills above the amount (minor units). */
export function quickTenders(due: number, unit = 100): number[] {
  if (due <= 0) return [];
  const steps = [5, 10, 20, 50, 100].map((n) => n * unit);
  const out = new Set<number>([due]);
  for (const step of steps) out.add(Math.ceil(due / step) * step);
  return [...out].sort((a, b) => a - b).slice(0, 4);
}

/** Tip preset for part of a check: the server's preset (whole check, pre-tax) in proportion. */
export function proportionalTip(presetAmount: number, payAmount: number, checkTotal: number): number {
  if (checkTotal <= 0 || payAmount >= checkTotal) return presetAmount;
  return divRoundHalfUp(presetAmount * payAmount, checkTotal);
}

/** Payments (POS-04): splits, tips, card on the reader, cash with change, partial payments, close. */
export function PaymentPanel({
  check,
  overlaid,
  onDone,
}: {
  check: Check;
  overlaid: OverlaidCheck | null;
  onDone: () => void;
  onClosed?: () => void;
}) {
  const t = useTranslations("pos.pay");
  const tc = useTranslations("common");
  const th = useTranslations("posHouse");
  const { loc, currency, online, queue, fail } = usePos();
  const format = useMoney();
  const syncing = overlaid?.syncing ?? false;
  const payments = useCheckPayments(loc, check.id, online && !overlaid?.pendingItemIds.size && check.number > 0);
  const due = check.balance_due.amount - (online ? (payments.data?.pending.amount ?? 0) : 0);

  const [mode, setMode] = useState<SplitMode>("full");
  const [ways, setWays] = useState(2);
  const [itemIds, setItemIds] = useState<string[]>([]);
  const [amount, setAmount] = useState<number | null>(null);
  const [seat, setSeat] = useState<number | null>(null);
  const [tip, setTip] = useState<TipChoice>("none");
  const [customTip, setCustomTip] = useState<number | null>(null);
  const [tender, setTender] = useState<"card" | "cash" | "house">(online ? "card" : "cash");
  const [tendered, setTendered] = useState<number | null>(null);
  const [reader, setReader] = useDeviceSetting(loc, "reader");
  const [readerDraft, setReaderDraft] = useState("");
  const [drawerId] = useDeviceSetting(loc, "drawer");
  const canDrawer = useCan("payments.cash_drawer");
  const sessions = useDrawerSessions(loc, canDrawer && online);
  // Cash goes into an open drawer. Someone who can open one is told before the payment is queued, not
  // after "Paid in full" has already been shown. Offline, or without drawer rights, the server decides.
  const noOpenDrawer = canDrawer && online && !!sessions.data && !sessions.data.some((s) => s.status === "open");
  const [cardPaymentId, setCardPaymentId] = useState<string | null>(null);

  const split = useSplit(loc, check.id, mode === "full" || !online || syncing ? null : mode, ways, itemIds);
  const card = useCardPayment(loc, check.id, currency);
  const cancel = useCancelPayment(loc, check.id);

  const payAmount = Math.min(amount ?? due, Math.max(due, 0));
  const tipOptions = payments.data?.tip_options ?? [];
  const tipAmount =
    tip === "none"
      ? 0
      : tip === "custom"
        ? (customTip ?? 0)
        : proportionalTip(
            tipOptions.find((o) => o.percent_bp === tip)?.amount.amount ?? 0,
            payAmount,
            check.total.amount,
          );
  const cardPayment = payments.data?.payments.find((p) => p.id === cardPaymentId) ?? card.data;
  const cardOffline = !online;
  const unsentOnTable = check.mode === "table" && check.items.some((i) => i.status === "unsent" || i.status === "held");
  const fullyPaid = check.balance_due.amount === 0 && check.total.amount > 0;
  const overpaid = check.balance_due.amount < 0;

  const resetForNext = () => {
    setAmount(null);
    setSeat(null);
    setTip("none");
    setCustomTip(null);
    setTendered(null);
  };

  const chargeCard = () => {
    if (!reader) return;
    card.mutate(
      { amount: payAmount, tip: tipAmount, readerId: reader, seat },
      {
        onSuccess: (p) => {
          setCardPaymentId(p.id);
          if (p.status === "succeeded") {
            toast({
              tone: "success",
              title: t("cardApproved", { amount: format({ amount: p.amount.amount + p.tip.amount, currency }) }),
            });
            resetForNext();
          }
        },
        onError: (e) => {
          if (!(e instanceof ApiError)) toast({ tone: "error", title: t("cardNoConnection") });
          else fail(e);
        },
      },
    );
  };

  const takeCash = () => {
    const given = tendered ?? payAmount + tipAmount;
    if (given < payAmount + tipAmount) return;
    queue.payCash(
      check.id,
      check.table_label,
      { amount: payAmount, tip: tipAmount, tendered: given, seat, drawer_id: drawerId || null },
      currency,
    );
    toast({
      tone: "success",
      title: t("cashTaken"),
      description: t("changeDue", { change: format({ amount: given - payAmount - tipAmount, currency }) }),
    });
    resetForNext();
  };

  const cashShort = tendered !== null && tendered < payAmount + tipAmount;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-3">
        <Button variant="ghost" icon={<ArrowLeftIcon aria-hidden weight="bold" className="size-5" />} onClick={onDone}>
          {t("backToOrder")}
        </Button>
        <h2 className="text-h2 font-semibold">{t("title")}</h2>
        {overlaid?.estimated ? <Badge tone="warning">{t("estimated")}</Badge> : null}
      </div>

      <div className="flex flex-wrap items-end gap-6" aria-live="polite">
        <div>
          <p className="text-label text-muted">{t("balanceDue")}</p>
          <MoneyText value={{ amount: Math.max(due, 0), currency }} className="text-display font-bold" />
        </div>
        <div>
          <p className="text-label text-muted">{t("total")}</p>
          <MoneyText value={check.total} className="text-h2 font-semibold" />
        </div>
      </div>

      {fullyPaid || overpaid ? (
        <CloseSection check={check} unsentOnTable={unsentOnTable} overpaid={overpaid} />
      ) : (
        <>
          <section aria-labelledby="pay-split" className="flex flex-col gap-3">
            <h3 id="pay-split" className="text-h3 font-semibold">
              {t("split")}
            </h3>
            <ChoiceChips
              label={t("split")}
              value={mode}
              onChange={(m) => {
                setMode(m);
                setAmount(null);
                setSeat(null);
              }}
              options={[
                { value: "full", label: t("splitFull") },
                { value: "even", label: t("splitEven") },
                { value: "seat", label: t("splitSeat") },
                { value: "items", label: t("splitItems") },
              ]}
            />
            {mode !== "full" && (!online || syncing) ? (
              <p className="text-label text-muted">{t("splitNeedsSync")}</p>
            ) : null}
            {mode === "even" ? (
              <Stepper
                label={t("ways")}
                value={ways}
                onChange={setWays}
                min={2}
                max={20}
                decreaseLabel={t("fewerWays")}
                increaseLabel={t("moreWays")}
              />
            ) : null}
            {mode === "items" ? (
              <fieldset className="grid grid-cols-2 gap-2">
                <legend className="sr-only">{t("pickItems")}</legend>
                {check.items
                  .filter((i) => ["unsent", "held", "sent"].includes(i.status))
                  .map((i) => (
                    <label key={i.id} className="flex min-h-12 items-center gap-2 rounded-md border border-border px-3">
                      <input
                        type="checkbox"
                        className="size-5"
                        checked={itemIds.includes(i.id)}
                        onChange={(e) =>
                          setItemIds((s) => (e.target.checked ? [...s, i.id] : s.filter((x) => x !== i.id)))
                        }
                      />
                      <span className="flex-1">{t("itemLine", { qty: i.quantity, name: i.name })}</span>
                      <MoneyText value={i.line_total} className="text-label" />
                    </label>
                  ))}
              </fieldset>
            ) : null}
            {mode !== "full" && split.data ? (
              <ul className="flex flex-wrap gap-2" aria-label={t("parts")}>
                {split.data.map((part, n) => (
                  <li key={`${part.label}-${n}`}>
                    <Button
                      size="lg"
                      variant={amount === part.amount.amount && seat === part.seat ? "primary" : "secondary"}
                      onClick={() => {
                        setAmount(part.amount.amount);
                        setSeat(part.seat);
                      }}
                    >
                      {part.seat
                        ? t("partSeat", { seat: part.seat, amount: format(part.amount) })
                        : mode === "even"
                          ? t("partEven", { n: n + 1, ways, amount: format(part.amount) })
                          : t("partItems", { amount: format(part.amount) })}
                    </Button>
                  </li>
                ))}
              </ul>
            ) : mode !== "full" && split.isFetching ? (
              <Spinner label={tc("loading")} />
            ) : null}
          </section>

          <section aria-labelledby="pay-amount" className="flex flex-col gap-3">
            <h3 id="pay-amount" className="text-h3 font-semibold">
              {t("amountAndTip")}
            </h3>
            <div className="max-w-xs">
              <MoneyInput
                label={t("amount")}
                value={amount ?? Math.max(due, 0)}
                onChange={setAmount}
                currency={currency}
                invalidMessage={t("badAmount")}
                helper={
                  payAmount < due ? t("partial", { left: format({ amount: due - payAmount, currency }) }) : undefined
                }
                error={amount !== null && amount > due ? t("tooMuch") : undefined}
              />
            </div>
            <ChoiceChips<TipChoice>
              label={t("tip")}
              value={tip}
              onChange={setTip}
              options={[
                { value: "none", label: t("noTip") },
                ...tipOptions.map((o) => ({
                  value: o.percent_bp as TipChoice,
                  label: t("tipPreset", {
                    percent: o.percent_bp / 100,
                    amount: format({
                      amount: proportionalTip(o.amount.amount, payAmount, check.total.amount),
                      currency,
                    }),
                  }),
                })),
                { value: "custom", label: t("customTip") },
              ]}
            />
            {tip === "custom" ? (
              <div className="max-w-xs">
                <MoneyInput
                  label={t("customTipLabel")}
                  value={customTip}
                  onChange={setCustomTip}
                  currency={currency}
                  invalidMessage={t("badAmount")}
                />
              </div>
            ) : null}
          </section>

          <section aria-labelledby="pay-tender" className="flex flex-col gap-3">
            <h3 id="pay-tender" className="text-h3 font-semibold">
              {t("tender")}
            </h3>
            <ChoiceChips
              label={t("tender")}
              value={tender}
              onChange={setTender}
              options={[
                { value: "card", label: t("card") },
                { value: "cash", label: t("cash") },
                { value: "house", label: th("tender") },
              ]}
            />
            {tender === "card" ? (
              cardOffline ? (
                <p className="flex items-center gap-2 rounded-md bg-warning-bg p-3 text-warning">
                  <WifiSlashIcon aria-hidden weight="bold" className="size-5" />
                  {t("cardOffline")}
                </p>
              ) : !reader ? (
                <form
                  className="flex max-w-md items-end gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (readerDraft.trim()) setReader(readerDraft.trim());
                  }}
                >
                  <div className="flex-1">
                    <Input
                      label={t("readerId")}
                      helper={t("readerHelp")}
                      value={readerDraft}
                      onChange={(e) => setReaderDraft(e.target.value)}
                    />
                  </div>
                  <Button type="submit">{t("saveReader")}</Button>
                </form>
              ) : (
                <div className="flex flex-col gap-3" aria-live="polite">
                  <p className="flex items-center gap-2 text-label text-muted">
                    {t("reader", { reader })}
                    <Button size="sm" variant="ghost" onClick={() => setReader("")}>
                      {t("changeReader")}
                    </Button>
                  </p>
                  {cardPayment?.status === "pending" ? (
                    <div className="flex items-center gap-3 rounded-md bg-info-bg p-3 text-info">
                      <Spinner />
                      <span className="flex-1">{t("waitingForCard")}</span>
                      <Button
                        size="sm"
                        loading={cancel.isPending}
                        onClick={() => cancel.mutate(cardPayment.id, { onError: fail })}
                      >
                        {t("cancelCard")}
                      </Button>
                    </div>
                  ) : cardPayment?.status === "failed" ? (
                    <p role="alert" className="flex items-center gap-2 rounded-md bg-danger-bg p-3 text-danger">
                      <WarningOctagonIcon aria-hidden weight="bold" className="size-5" />
                      {t("cardFailed", { reason: cardPayment.failure_message || t("cardDeclined") })}
                    </p>
                  ) : null}
                  <Button
                    variant="primary"
                    size="xl"
                    disabled={syncing || payAmount <= 0 || cardPayment?.status === "pending"}
                    loading={card.isPending}
                    icon={<CreditCardIcon aria-hidden weight="bold" className="size-6" />}
                    onClick={chargeCard}
                  >
                    {t("charge", { amount: format({ amount: payAmount + tipAmount, currency }) })}
                  </Button>
                  {syncing ? <p className="text-caption text-muted">{t("waitForSync")}</p> : null}
                </div>
              )
            ) : tender === "house" ? (
              <HouseTender
                checkId={check.id}
                amount={payAmount}
                tip={tipAmount}
                seat={seat}
                due={due}
                disabled={syncing}
                onCharged={resetForNext}
              />
            ) : (
              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap gap-2">
                  {quickTenders(payAmount + tipAmount).map((v) => (
                    <Button
                      key={v}
                      size="lg"
                      variant={tendered === v ? "primary" : "secondary"}
                      onClick={() => setTendered(v)}
                    >
                      {format({ amount: v, currency })}
                    </Button>
                  ))}
                </div>
                <div className="max-w-xs">
                  <MoneyInput
                    label={t("tendered")}
                    value={tendered}
                    onChange={setTendered}
                    currency={currency}
                    invalidMessage={t("badAmount")}
                    error={cashShort ? t("notEnough") : undefined}
                  />
                </div>
                {noOpenDrawer ? (
                  <p role="alert" className="flex items-center gap-2 rounded-md bg-warning-bg p-3 text-warning">
                    <WarningOctagonIcon aria-hidden weight="bold" className="size-5" />
                    {t("noOpenDrawer")}
                  </p>
                ) : null}
                <p className="text-h3" aria-live="polite">
                  {t("change", {
                    amount: format({
                      amount: Math.max(0, (tendered ?? payAmount + tipAmount) - payAmount - tipAmount),
                      currency,
                    }),
                  })}
                </p>
                <Button
                  variant="primary"
                  size="xl"
                  disabled={payAmount <= 0 || cashShort || noOpenDrawer}
                  icon={<MoneyIcon aria-hidden weight="bold" className="size-6" />}
                  onClick={takeCash}
                >
                  {t("takeCash", { amount: format({ amount: payAmount + tipAmount, currency }) })}
                </Button>
              </div>
            )}
          </section>
        </>
      )}

      <PaymentsList check={check} overlaid={overlaid} payments={payments.data?.payments ?? []} />
    </div>
  );
}

function CloseSection({ check, unsentOnTable, overpaid }: { check: Check; unsentOnTable: boolean; overpaid: boolean }) {
  const t = useTranslations("pos.pay");
  const { queue } = usePos();
  return (
    <section
      className="flex flex-col gap-3 rounded-md border border-success bg-success-bg p-4 text-success"
      aria-live="polite"
    >
      <p className="flex items-center gap-2 text-h3 font-semibold">
        <SealCheckIcon aria-hidden weight="bold" className="size-6" />
        {overpaid ? t("overpaid") : t("paidInFull")}
      </p>
      {unsentOnTable ? <p>{t("sendFirst")}</p> : null}
      <Button
        variant="primary"
        size="xl"
        disabled={unsentOnTable || overpaid}
        onClick={() => queue.close(check.id, check.table_label)}
      >
        {t("closeCheck")}
      </Button>
    </section>
  );
}

/** Payments on the check (server) plus cash still queued offline; refunds with approval. */
export function PaymentsList({
  check,
  overlaid,
  payments,
}: {
  check: Check;
  overlaid: OverlaidCheck | null;
  payments: Payment[];
}) {
  const t = useTranslations("pos.pay");
  const th = useTranslations("posHouse");
  const { currency, online } = usePos();
  const [refunding, setRefunding] = useState<Payment | null>(null);
  const pending = overlaid?.pendingPayments ?? [];
  if (!payments.length && !pending.length) return null;
  return (
    <section aria-labelledby="pay-list" className="flex flex-col gap-2">
      <h3 id="pay-list" className="text-h3 font-semibold">
        {t("payments")}
      </h3>
      <ul className="flex flex-col gap-1">
        {payments.map((p) => (
          <li key={p.id} className="flex items-center gap-3 rounded-md border border-border p-3">
            <span className="flex flex-1 flex-col">
              <span>
                {p.tender === "card"
                  ? t("cardLine", { brand: p.card_brand || t("card"), last4: p.card_last4 || "····" })
                  : p.tender === "house"
                    ? th("line")
                    : t("cashLine")}
              </span>
              {p.refunded_amount.amount || p.refunded_tip.amount ? (
                <span className="text-caption text-muted">
                  {t("refundedLabel")}{" "}
                  <MoneyText value={{ amount: p.refunded_amount.amount + p.refunded_tip.amount, currency }} />
                </span>
              ) : null}
            </span>
            <Badge tone={p.status === "succeeded" ? "success" : p.status === "pending" ? "info" : "danger"}>
              {t(`status.${p.status}`)}
            </Badge>
            <MoneyText value={{ amount: p.amount.amount + p.tip.amount, currency }} className="font-semibold" />
            {p.status === "succeeded" || p.status === "partially_refunded" ? (
              <Button size="sm" variant="ghost" disabled={!online} onClick={() => setRefunding(p)}>
                {t("refund")}
              </Button>
            ) : null}
          </li>
        ))}
        {pending.map((p) => (
          <li key={p.id} className="flex items-center gap-3 rounded-md border border-dashed border-border-strong p-3">
            <span className="flex-1">{t("cashLine")}</span>
            <Badge tone="warning">{t("status.queued")}</Badge>
            <MoneyText value={{ amount: p.amount + p.tip, currency }} className="font-semibold" />
          </li>
        ))}
      </ul>
      <RefundDialog checkId={check.id} payment={refunding} onClose={() => setRefunding(null)} />
    </section>
  );
}
