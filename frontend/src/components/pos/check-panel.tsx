"use client";

import {
  ArrowsClockwiseIcon,
  CheckCircleIcon,
  DotsThreeOutlineIcon,
  FireIcon,
  HandIcon,
  PaperPlaneTiltIcon,
  ReceiptIcon,
  WarningOctagonIcon,
  WalletIcon,
} from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { cn } from "@/lib/cn";
import type { Catalog, Check, OrderItem } from "@/lib/api/orders";
import type { OverlaidCheck } from "@/lib/api/pos-offline";
import { useSurface } from "@/lib/surface";

import { CheckActionsSheet } from "./check-actions";
import { LineSheet } from "./line-sheet";
import { COURSES } from "./courses";
import { usePos } from "./pos-context";

const VISIBLE = new Set(["unsent", "held", "sent", "voided"]);

export function groupByCourse(items: OrderItem[]): { course: string; items: OrderItem[] }[] {
  const order = [
    ...COURSES,
    ...new Set(items.map((i) => i.course).filter((c) => !(COURSES as readonly string[]).includes(c))),
  ];
  return order
    .map((course) => ({ course, items: items.filter((i) => i.course === course && VISIBLE.has(i.status)) }))
    .filter((g) => g.items.length > 0);
}

/** Check panel (380 px): seats, lines by course, server totals, Send and Pay pinned at the bottom. */
export function CheckPanel({
  check,
  overlaid,
  title,
  catalog,
  paying,
  onPay,
  onOpenCheck,
}: {
  check: Check;
  overlaid: OverlaidCheck | null;
  title: string;
  catalog: Catalog | undefined;
  paying: boolean;
  onPay: () => void;
  onOpenCheck: (id: string) => void;
}) {
  const t = useTranslations("pos.check");
  const tc = useTranslations("common");
  const { queue } = usePos();
  const [lineId, setLineId] = useState<string | null>(null);
  const [actions, setActions] = useState(false);
  const [blocked, setBlocked] = useState<OrderItem[]>([]);
  const [holdCourse, setHoldCourse] = useState<string | null>(null);

  const unsent = check.items.filter((i) => i.status === "unsent");
  const groups = groupByCourse(check.items);
  const line = check.items.find((i) => i.id === lineId) ?? null;
  const is86d = (i: OrderItem) => catalog?.items.find((c) => c.id === i.item_id)?.is_86d ?? false;

  const send = () => {
    const gone = unsent.filter(is86d);
    if (gone.length) return setBlocked(gone);
    queue.send(check.id, check.table_label);
  };

  return (
    <aside aria-label={t("label", { title })} className="flex w-95 shrink-0 flex-col border-l border-border bg-surface">
      <header className="flex items-start gap-2 border-b border-border p-4">
        <div className="flex min-w-0 flex-1 flex-col">
          <h2 className="truncate text-h2 font-bold tracking-tight">{title}</h2>
          <p className="text-caption text-muted">
            {check.number
              ? t("meta", { number: check.number, covers: check.covers, server: check.server_name })
              : t("metaNew", { covers: check.covers, server: check.server_name })}
          </p>
        </div>
        {overlaid?.syncing ? (
          <Badge tone="warning" icon={<ArrowsClockwiseIcon aria-hidden className="size-4" />}>
            {t("syncing")}
          </Badge>
        ) : null}
        <Button
          size="lg"
          variant="ghost"
          aria-label={t("more")}
          icon={<DotsThreeOutlineIcon aria-hidden weight="bold" className="size-6" />}
          onClick={() => setActions(true)}
        />
      </header>

      <div className="flex-1 overflow-y-auto">
        {check.notes ? <p className="m-3 rounded-sm bg-info-bg p-3 text-label text-info">{check.notes}</p> : null}
        {groups.length === 0 ? (
          <div className="flex flex-col items-center gap-3 p-10 text-center text-muted">
            <ReceiptIcon aria-hidden className="size-12 text-subtle" />
            <p className="text-body-touch">{t("empty")}</p>
          </div>
        ) : (
          groups.map((g) => {
            const pending = g.items.filter((i) => i.status === "unsent" || i.status === "held");
            const held = g.items.filter((i) => i.status === "held");
            return (
              <section key={g.course} aria-label={t(`courseName.${g.course}`)} className="border-b border-border">
                <div className="flex items-center gap-2 bg-surface-sunken px-4 py-2">
                  <h3 className="flex-1 text-label font-semibold">{t(`courseName.${g.course}`)}</h3>
                  {held.length ? (
                    <Badge tone="warning">{held[0]?.fire_at ? <FireAt at={held[0].fire_at} /> : t("held")}</Badge>
                  ) : null}
                  {pending.length && !held.length ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={<HandIcon aria-hidden className="size-4" />}
                      onClick={() => setHoldCourse(g.course)}
                    >
                      {t("hold")}
                    </Button>
                  ) : null}
                  {pending.length ? (
                    <Button
                      size="sm"
                      variant="secondary"
                      icon={<FireIcon aria-hidden className="size-4" />}
                      onClick={() => queue.course(check.id, check.table_label, g.course, "fire")}
                    >
                      {t("fire")}
                    </Button>
                  ) : null}
                </div>
                <ul>
                  {g.items.map((item) => (
                    <li key={item.id}>
                      <CheckLine item={item} onClick={() => setLineId(item.id)} />
                    </li>
                  ))}
                </ul>
              </section>
            );
          })
        )}
        {check.discounts.length ? (
          <ul className="border-b border-border px-4 py-2">
            {check.discounts.map((d) => (
              <li key={d.id} className="flex justify-between gap-2 py-1 text-label">
                <span>{d.is_comp ? t("compNamed", { name: d.name }) : d.name}</span>
                <MoneyText value={{ ...d.amount, amount: -d.amount.amount }} />
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      <Totals check={check} estimated={overlaid?.estimated ?? false} />

      <div className="flex flex-col gap-3 border-t border-border bg-surface p-4 shadow-2">
        {!paying ? (
          <>
            <Button
              size="xl"
              fullWidth
              variant={unsent.length && check.mode !== "counter" ? "primary" : "secondary"}
              disabled={!unsent.length}
              icon={<PaperPlaneTiltIcon aria-hidden weight="bold" className="size-6" />}
              onClick={send}
            >
              {unsent.length ? t("sendCount", { count: unsent.reduce((s, i) => s + i.quantity, 0) }) : t("send")}
            </Button>
            <Button
              size="xl"
              fullWidth
              variant={!unsent.length || check.mode === "counter" ? "primary" : "secondary"}
              disabled={!check.items.some((i) => i.status !== "removed" && i.status !== "voided")}
              icon={<WalletIcon aria-hidden weight="bold" className="size-6" />}
              onClick={onPay}
            >
              {t("pay")}
            </Button>
          </>
        ) : (
          <p className="text-center text-label text-muted">{t("paying")}</p>
        )}
      </div>

      <LineSheet check={check} item={line} syncing={overlaid?.syncing ?? false} onClose={() => setLineId(null)} />
      <CheckActionsSheet
        open={actions}
        check={check}
        syncing={overlaid?.syncing ?? false}
        onClose={() => setActions(false)}
        onOpenCheck={onOpenCheck}
      />
      <HoldDialog
        course={holdCourse}
        onClose={() => setHoldCourse(null)}
        onHold={(fireAt) => {
          if (holdCourse) queue.course(check.id, check.table_label, holdCourse, "hold", fireAt);
          setHoldCourse(null);
        }}
      />
      <Dialog
        open={blocked.length > 0}
        onOpenChange={(open) => !open && setBlocked([])}
        title={t("blockedTitle")}
        description={t("blockedBody", { items: blocked.map((i) => i.name).join(", ") })}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setBlocked([])}>{tc("cancel")}</Button>
            <Button
              variant="danger"
              onClick={() => {
                for (const i of blocked) queue.removeItem(check.id, check.table_label, i.id);
                const rest = unsent.filter((i) => !blocked.includes(i)).map((i) => i.id);
                if (rest.length) queue.send(check.id, check.table_label, rest);
                setBlocked([]);
              }}
            >
              {t("removeAndSend")}
            </Button>
          </>
        }
      />
    </aside>
  );
}

function FireAt({ at }: { at: string }) {
  const t = useTranslations("pos.check");
  const format = useFormatter();
  const { location } = useSurface();
  return (
    <>
      {t("firesAt", {
        time: format.dateTime(new Date(at), { hour: "numeric", minute: "2-digit", timeZone: location.timezone }),
      })}
    </>
  );
}

/** CheckLine (§4.8): seat chip, qty, name, modifiers indented, price right; unsent dashed, voided struck. */
function CheckLine({ item, onClick }: { item: OrderItem; onClick: () => void }) {
  const t = useTranslations("pos.check");
  const voided = item.status === "voided";
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex min-h-14 w-full flex-col gap-1 border-l-4 px-3 py-3 text-left hover:bg-surface-sunken focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus",
        item.status === "unsent" ? "border-dashed border-border-strong" : "border-solid border-primary",
        item.status === "held" && "border-warning",
        voided && "border-border text-muted line-through",
      )}
    >
      <span className="flex w-full items-start gap-2">
        <span className="tabular rounded-full bg-surface-sunken px-2 text-caption font-semibold text-muted">
          {item.seat ? t("seatShort", { n: item.seat }) : t("sharedShort")}
        </span>
        <span className="tabular font-semibold">{t("qty", { n: item.quantity })}</span>
        <span className="flex-1 text-body-touch leading-tight font-medium">{item.name}</span>
        <MoneyText
          value={item.line_subtotal}
          className={cn("text-body-touch font-semibold", item.is_comp && "line-through")}
        />
      </span>
      {item.modifiers.length ? (
        <span className="pl-12 text-label text-muted">{item.modifiers.map((m) => m.name).join(", ")}</span>
      ) : null}
      {item.notes ? <span className="pl-12 text-label text-muted italic">{item.notes}</span> : null}
      {item.allergy ? (
        <span className="ml-12 flex items-center gap-1 rounded-sm bg-danger px-2 py-1 text-label font-semibold text-inverse">
          <WarningOctagonIcon aria-hidden weight="bold" className="size-4" />
          {t("allergy", { note: item.allergy })}
        </span>
      ) : null}
      <span className="flex flex-wrap gap-1 pl-12">
        {item.status === "unsent" ? <Badge>{t("status.unsent")}</Badge> : null}
        {item.status === "held" ? <Badge tone="warning">{t("status.held")}</Badge> : null}
        {voided ? <Badge tone="danger">{t("status.voided")}</Badge> : null}
        {item.is_comp ? <Badge tone="info">{t("comp")}</Badge> : null}
        {item.made_at && !voided ? (
          <Badge tone="success" icon={<CheckCircleIcon aria-hidden weight="bold" className="size-4" />}>
            {t("ready")}
          </Badge>
        ) : null}
      </span>
    </button>
  );
}

function Totals({ check, estimated }: { check: Check; estimated: boolean }) {
  const t = useTranslations("pos.check");
  const row = (label: string, value: Check["total"], strong = false, negative = false) => (
    <div
      className={cn(
        "flex justify-between gap-2",
        strong ? "items-baseline pt-1 text-h2 font-bold tracking-tight" : "text-body text-muted",
      )}
    >
      <dt>{label}</dt>
      <dd>
        <MoneyText value={negative ? { ...value, amount: -value.amount } : value} />
      </dd>
    </div>
  );
  return (
    <div className="border-t border-border bg-surface-sunken px-4 py-3" aria-live="polite">
      <dl className="tabular flex flex-col gap-1">
        {row(t("subtotal"), check.subtotal)}
        {check.discount_total.amount ? row(t("discounts"), check.discount_total, false, true) : null}
        {check.service_charge_total.amount ? row(t("serviceCharge"), check.service_charge_total) : null}
        {row(check.prices_include_tax ? t("taxIncluded") : t("tax"), check.tax_total)}
        {row(t("total"), check.total, true)}
        {check.paid_total.amount ? row(t("paid"), check.paid_total) : null}
        {check.paid_total.amount ? row(t("balance"), check.balance_due, true) : null}
      </dl>
      {estimated ? <p className="mt-1 text-caption text-muted">{t("estimated")}</p> : null}
    </div>
  );
}

function HoldDialog({
  course,
  onClose,
  onHold,
}: {
  course: string | null;
  onClose: () => void;
  onHold: (fireAt: string | null) => void;
}) {
  const t = useTranslations("pos.check");
  const tc = useTranslations("common");
  const [time, setTime] = useState("");
  const [error, setError] = useState<string | null>(null);
  const submit = () => {
    if (!time) return onHold(null);
    const [h, m] = time.split(":").map(Number);
    const at = new Date();
    at.setHours(h ?? 0, m ?? 0, 0, 0);
    if (at.getTime() <= Date.now()) return setError(t("fireAtPast"));
    onHold(at.toISOString());
  };
  return (
    <Dialog
      open={course !== null}
      onOpenChange={(open) => {
        if (!open) {
          setTime("");
          setError(null);
          onClose();
        }
      }}
      title={course ? t("holdTitle", { course: t(`courseName.${course}`) }) : ""}
      description={t("holdBody")}
      closeLabel={tc("close")}
      footer={
        <>
          <Button onClick={onClose}>{tc("cancel")}</Button>
          <Button variant="primary" onClick={submit}>
            {time ? t("holdUntil") : t("hold")}
          </Button>
        </>
      }
    >
      <Input
        type="time"
        label={t("fireAt")}
        helper={t("fireAtHelp")}
        value={time}
        error={error ?? undefined}
        onChange={(e) => setTime(e.target.value)}
      />
    </Dialog>
  );
}
