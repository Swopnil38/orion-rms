"use client";

import { ArrowLeftIcon, CashRegisterIcon, CheckCircleIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import {
  useCloseDrawer,
  useDeviceSetting,
  useDrawerMovement,
  useDrawerSessions,
  useDrawers,
  useOpenDrawer,
  type DrawerSession,
} from "@/lib/api/payments";
import type { Money } from "@/lib/format";
import { useCan, useMoney, useSurface } from "@/lib/surface";

import { MoneyInput } from "./money-input";
import { usePos } from "./pos-context";
import { ReasonPicker } from "./reason-picker";

function asMoney(value: unknown): Money | null {
  if (value && typeof value === "object" && "amount" in value && "currency" in value) {
    const v = value as { amount: unknown; currency: unknown };
    if (typeof v.amount === "number" && typeof v.currency === "string")
      return { amount: v.amount, currency: v.currency };
  }
  return null;
}

/** Cash drawers (POS-08, J-04): open with a counted float, pay-ins/outs, blind close, over/short. */
export function DrawerScreen({ onBack }: { onBack: () => void }) {
  const t = useTranslations("pos.drawer");
  const tc = useTranslations("common");
  const { loc, online } = usePos();
  const canDrawer = useCan("payments.cash_drawer");
  const drawers = useDrawers(loc, canDrawer && online);
  const sessions = useDrawerSessions(loc, canDrawer && online);
  const [deviceDrawer, setDeviceDrawer] = useDeviceSetting(loc, "drawer");

  return (
    <div className="flex flex-1 justify-center overflow-y-auto p-6">
      <div className="flex w-full max-w-4xl flex-col gap-6">
        <div className="flex items-center gap-3">
          <Button
            variant="ghost"
            icon={<ArrowLeftIcon aria-hidden weight="bold" className="size-5" />}
            onClick={onBack}
          >
            {t("back")}
          </Button>
          <h1 className="text-h1 font-bold">{t("title")}</h1>
        </div>
        {!online ? (
          <p className="rounded-md bg-warning-bg p-4 text-warning">{t("offline")}</p>
        ) : !canDrawer ? (
          <p className="text-muted">{t("noPermission")}</p>
        ) : drawers.isPending || sessions.isPending ? (
          <div className="flex justify-center p-10">
            <Spinner label={tc("loading")} className="size-8" />
          </div>
        ) : drawers.isError || sessions.isError ? (
          <EmptyState
            icon={<CashRegisterIcon className="size-10" />}
            title={t("loadError")}
            body={t("loadErrorBody")}
            action={
              <Button
                onClick={() => {
                  void drawers.refetch();
                  void sessions.refetch();
                }}
              >
                {tc("retry")}
              </Button>
            }
          />
        ) : drawers.data.length === 0 ? (
          <EmptyState icon={<CashRegisterIcon className="size-10" />} title={t("none")} body={t("noneBody")} />
        ) : (
          <ul className="grid grid-cols-2 gap-4">
            {drawers.data.map((drawer) => {
              const forDrawer = sessions.data.filter((s) => s.drawer_id === drawer.id);
              const open = forDrawer.find((s) => s.status === "open") ?? null;
              const closed = forDrawer.filter((s) => s.status !== "open");
              return (
                <li key={drawer.id}>
                  <DrawerCard
                    name={drawer.name}
                    drawerId={drawer.id}
                    open={open}
                    closed={closed}
                    onThisTablet={deviceDrawer === drawer.id}
                    chooseHere={() => setDeviceDrawer(drawer.id)}
                  />
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}

function DrawerCard({
  name,
  drawerId,
  open,
  closed,
  onThisTablet,
  chooseHere,
}: {
  name: string;
  drawerId: string;
  open: DrawerSession | null;
  closed: DrawerSession[];
  onThisTablet: boolean;
  chooseHere: () => void;
}) {
  const t = useTranslations("pos.drawer");
  const tc = useTranslations("common");
  const { loc, currency, fail } = usePos();
  const format = useFormatter();
  const money = useMoney();
  const { location } = useSurface();
  const openDrawer = useOpenDrawer(loc, currency);
  const movement = useDrawerMovement(loc, currency);
  const closeDrawer = useCloseDrawer(loc, currency);
  const [float, setFloat] = useState<number | null>(null);
  const [dialog, setDialog] = useState<"pay_in" | "pay_out" | "close" | null>(null);
  const [amount, setAmount] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<DrawerSession | null>(null);
  const time = (iso: string) =>
    format.dateTime(new Date(iso), { hour: "numeric", minute: "2-digit", timeZone: location.timezone });
  const expected = asMoney(open?.expected_cash);

  const finish = () => {
    setDialog(null);
    setAmount(null);
    setReason("");
  };

  const submitDialog = () => {
    if (!open || amount === null) return;
    if (dialog === "close") {
      closeDrawer.mutate(
        { sessionId: open.id, counted: amount },
        {
          onSuccess: (session) => {
            setResult(session);
            finish();
          },
          onError: fail,
        },
      );
    } else if (dialog) {
      movement.mutate(
        {
          sessionId: open.id,
          kind: dialog,
          amount,
          reason: reason || t(dialog === "pay_in" ? "payInDefault" : "payOutDefault"),
        },
        {
          onSuccess: () => {
            toast({
              tone: "success",
              title: t(dialog === "pay_in" ? "paidIn" : "paidOut", { amount: money({ amount, currency }) }),
            });
            finish();
          },
          onError: fail,
        },
      );
    }
  };

  return (
    <Card className="flex flex-col gap-4">
      <CardHeader
        title={name}
        description={open ? t("openSince", { name: open.opened_by_name, time: time(open.opened_at) }) : t("closedNow")}
        actions={open ? <Badge tone="success">{t("open")}</Badge> : <Badge>{t("closed")}</Badge>}
      />
      {open ? (
        <>
          <dl className="grid grid-cols-2 gap-2">
            <div>
              <dt className="text-label text-muted">{t("float")}</dt>
              <dd>
                <MoneyText value={open.opening_float} className="font-semibold" />
              </dd>
            </div>
            {expected ? (
              <div>
                <dt className="text-label text-muted">{t("expected")}</dt>
                <dd>
                  <MoneyText value={expected} className="font-semibold" />
                </dd>
              </div>
            ) : null}
          </dl>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setDialog("pay_in")}>{t("payIn")}</Button>
            <Button onClick={() => setDialog("pay_out")}>{t("payOut")}</Button>
            <Button variant="primary" onClick={() => setDialog("close")}>
              {t("closeDrawer")}
            </Button>
          </div>
          {onThisTablet ? (
            <p className="flex items-center gap-2 text-label text-success">
              <CheckCircleIcon aria-hidden weight="bold" className="size-5" />
              {t("thisTablet")}
            </p>
          ) : (
            <Button size="sm" variant="ghost" className="self-start" onClick={chooseHere}>
              {t("useHere")}
            </Button>
          )}
        </>
      ) : (
        <form
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (float === null) return;
            openDrawer.mutate(
              { drawerId, float },
              {
                onSuccess: () => {
                  chooseHere();
                  setFloat(null);
                  toast({ tone: "success", title: t("opened", { name }) });
                },
                onError: fail,
              },
            );
          }}
        >
          <div className="flex-1">
            <MoneyInput
              label={t("countedFloat")}
              value={float}
              onChange={setFloat}
              currency={currency}
              invalidMessage={t("badAmount")}
              name={`float-${drawerId}`}
            />
          </div>
          <Button type="submit" variant="primary" disabled={float === null} loading={openDrawer.isPending}>
            {t("openDrawer")}
          </Button>
        </form>
      )}
      {closed.length ? (
        <ul className="flex flex-col gap-1 border-t border-border pt-3">
          {closed.map((s) => {
            const overShort = asMoney(s.over_short);
            return (
              <li key={s.id} className="flex flex-wrap items-center gap-2 text-label">
                <span className="flex-1 text-muted">
                  {t("closedSession", { time: s.closed_at ? time(s.closed_at) : "—" })}
                </span>
                {s.counted_cash ? <MoneyText value={s.counted_cash} /> : null}
                {overShort ? (
                  <Badge tone={overShort.amount === 0 ? "success" : "warning"}>
                    {overShort.amount === 0
                      ? t("balanced")
                      : overShort.amount > 0
                        ? t("over", { amount: money(overShort) })
                        : t("short", { amount: money({ ...overShort, amount: -overShort.amount }) })}
                  </Badge>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}

      <Dialog
        open={dialog !== null}
        onOpenChange={(next) => !next && finish()}
        title={dialog ? t(`dialog.${dialog}`, { name }) : ""}
        description={dialog === "close" ? t("blindBody") : undefined}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={finish}>{tc("cancel")}</Button>
            <Button
              variant="primary"
              disabled={amount === null || (dialog === "pay_out" && !reason)}
              loading={movement.isPending || closeDrawer.isPending}
              onClick={submitDialog}
            >
              {dialog ? t(`confirm.${dialog}`) : ""}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-4">
          <MoneyInput
            label={dialog === "close" ? t("countedCash") : t("amount")}
            value={amount}
            onChange={setAmount}
            currency={currency}
            invalidMessage={t("badAmount")}
            autoFocus
          />
          {dialog === "pay_out" ? (
            <ReasonPicker kind="pay_out" label={t("reason")} value={reason} onChange={setReason} />
          ) : null}
        </div>
      </Dialog>

      <Dialog
        open={result !== null}
        onOpenChange={(next) => !next && setResult(null)}
        title={t("closedTitle", { name })}
        closeLabel={tc("close")}
        footer={<Button onClick={() => setResult(null)}>{tc("close")}</Button>}
      >
        {result ? <CloseResult session={result} /> : null}
      </Dialog>
    </Card>
  );
}

function CloseResult({ session }: { session: DrawerSession }) {
  const t = useTranslations("pos.drawer");
  const money = useMoney();
  const expected = asMoney(session.expected_cash);
  const overShort = asMoney(session.over_short);
  return (
    <dl className="flex flex-col gap-2" aria-live="polite">
      <div className="flex justify-between">
        <dt>{t("countedCash")}</dt>
        <dd>
          <MoneyText value={session.counted_cash} />
        </dd>
      </div>
      {expected && overShort ? (
        <>
          <div className="flex justify-between">
            <dt>{t("expected")}</dt>
            <dd>
              <MoneyText value={expected} />
            </dd>
          </div>
          <div className="flex justify-between font-semibold">
            <dt>{t("overShort")}</dt>
            <dd className={overShort.amount < 0 ? "text-danger" : undefined}>{money(overShort)}</dd>
          </div>
        </>
      ) : (
        <p className="text-muted">{t("blindDone")}</p>
      )}
    </dl>
  );
}
